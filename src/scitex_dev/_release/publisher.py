#!/usr/bin/env python3
# Timestamp: 2026-04-28
# File: scitex_dev/_release_publisher.py

"""Smart `git tag` → PyPI publish helper.

The 2026-04-28 footgun: 13 ecosystem packages use ``release: published``
in their publish-pypi.yml, while 58 use ``push: tags: ['v*']``. After
``git tag v<X> && git push --no-follow-tags origin refs/tags/v<X>:refs/tags/v<X>``:

- tag-trigger workflows publish immediately
- release-trigger workflows do NOTHING — the operator must also run
  ``gh release create v<X>`` to fire the publish

Operators (and agents) forget the second step. This module bundles the
right sequence per repo into one call, idempotently.

Public API
----------

- ``publish_release(repo, version, notes=None, dry_run=False)``
  — detects the trigger, pushes the tag if needed, creates the GH
  release if needed. Returns a structured ``PublishResult`` with the
  steps it ran.

C7 (card-event producer)
-------------------------

When ``publish_release`` actually tags/publishes (not a dry-run, not an
idempotent no-op rerun), it shells out to ``scitex-todo emit-event
--type released`` so a `released` card-event lands on scitex-todo's
event bus (sibling of the C8 ``pulled`` producer in
``_cli/ecosystem/_cmds/_sync.py``). Best-effort: a missing/failing
scitex-todo CLI never fails the release.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PublishResult:
    repo: Path
    version: str
    trigger: str | None  # "release" | "tags" | None
    steps_run: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)

    def render(self) -> str:
        lines = [f"publish v{self.version} on {self.repo} (trigger={self.trigger})"]
        for s in self.steps_run:
            lines.append(f"  RAN     {s}")
        for s in self.skipped:
            lines.append(f"  SKIP    {s}")
        for s, why in self.failed:
            lines.append(f"  FAIL    {s}: {why}")
        return "\n".join(lines)


def _detect_trigger(repo: Path) -> str | None:
    wf = repo / ".github" / "workflows" / "publish-pypi.yml"
    if not wf.is_file():
        return None
    try:
        text = wf.read_text(encoding="utf-8")
    except OSError:
        return None
    if re.search(r"^\s*release:\s*$", text, re.MULTILINE):
        return "release"
    if re.search(r"^\s*tags:\s*$", text, re.MULTILINE):
        return "tags"
    return None


def _git(
    repo: Path, *args: str, check: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def _gh_release_exists(slug: str, version: str) -> tuple[bool | None, str]:
    """Whether the GitHub release is there; ``None`` and why, if unknown."""
    try:
        r = subprocess.run(
            ["gh", "release", "view", f"v{version}", "-R", slug, "--json", "tagName"],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None, "'gh' not found on PATH"
    if r.returncode == 0:
        return True, ""
    if "release not found" in r.stderr:
        return False, ""
    return None, r.stderr.strip() or f"gh exited {r.returncode}"


def _gh_repo_slug(repo: Path) -> str | None:
    r = _git(repo, "remote", "get-url", "origin")
    if r.returncode != 0:
        return None
    url = r.stdout.strip()
    m = re.search(r"[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def _shell_emit(repo_slug: str, version: str, *, card_id: str | None, actor: str) -> None:
    """Emit a ``released`` card-event for ``repo_slug`` via the scitex-todo CLI.

    Decoupled by SHELLING OUT (no import of scitex-todo) so a slow/absent
    consumer can't hang or break the release flow. Best-effort: if
    scitex-todo isn't on PATH or the emit fails, ``publish_release`` is
    unaffected. Unlike ``pulled`` (C8, default-quiet without a card_id),
    ``released`` is NOT default-quiet — the dispatcher's default rule is
    released->subscribers, so this is a real, notifying signal (C7
    contract): ``{type: "released", card_id, repo, version, actor, ts}``
    (``ts`` is stamped by the emitter, not the producer).
    """
    import subprocess

    args = [
        "scitex-todo",
        "emit-event",
        "--type",
        "released",
        "--repo",
        repo_slug,
        "--version",
        version,
        "--actor",
        actor,
    ]
    if card_id:
        args += ["--card-id", card_id]

    try:
        subprocess.run(args, check=False, capture_output=True)
    except OSError:
        pass  # scitex-todo not installed / not on PATH — never fail the release


#: Failure text when the commit to tag is not on the develop history.
SYNC_DEVELOP_FIRST = "sync main->develop first"


def _develop_ancestry(repo: Path, commit: str) -> tuple[bool | None, str]:
    """Is ``commit`` on origin/develop? ``None`` when origin has no develop.

    ``None`` needs an answer from origin. When origin does not answer, or
    develop cannot be fetched, nothing is known about the commit, so the
    result is ``False`` and no tag is made.

    Tag-triggered publish workflows refuse a tag whose commit is not on the
    develop history, and by then the tag is already public. Checking before
    the push keeps a refused release from leaving a dangling public tag.
    """
    # Exit 2 of `ls-remote --exit-code` means: origin answered, no such ref.
    asked = _git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/develop")
    if asked.returncode == 2:
        return None, "origin has no develop branch; ancestry check skipped"
    if asked.returncode != 0:
        return False, f"origin cannot be read: {asked.stderr.strip()}"
    fetch = _git(repo, "fetch", "-q", "origin", "refs/heads/develop")
    if fetch.returncode != 0:
        return False, f"origin/develop cannot be fetched: {fetch.stderr.strip()}"
    r = _git(repo, "merge-base", "--is-ancestor", commit, "FETCH_HEAD")
    if r.returncode == 0:
        return True, ""
    if r.returncode == 1:
        return False, (
            f"commit {commit[:12]} is not on origin/develop; {SYNC_DEVELOP_FIRST}"
        )
    return False, f"ancestry check failed: {r.stderr.strip()}"


def _emit_released_event(
    rep: PublishResult,
    *,
    actor: str = "scitex-dev",
    card_id: str | None = None,
    emit_fn=None,
) -> None:
    """Fire a ``released`` event for a release that ACTUALLY did something.

    Only fires when THIS call newly created the tag or newly created the
    GH release (the two "real work happened" signals in ``rep.steps_run``)
    — an idempotent rerun against an already-tagged/-released version
    (see ``rep.skipped``) emits nothing, so no-op reruns stay quiet.
    ``emit_fn`` is the injection seam for tests (default = real shell-out).
    """
    slug = _gh_repo_slug(rep.repo)
    if not slug:
        return
    emit = emit_fn or _shell_emit
    emit(slug, rep.version, card_id=card_id, actor=actor)


def publish_release(
    repo: Path,
    version: str,
    notes: str | None = None,
    dry_run: bool = False,
    *,
    actor: str = "scitex-dev",
    card_id: str | None = None,
    emit_fn=None,
) -> PublishResult:
    """Tag (if missing), push, and create GH release (if needed)."""
    trigger = _detect_trigger(repo)
    rep = PublishResult(repo=repo, version=version, trigger=trigger)

    # 0. The commit to tag must already be on the develop history (or the
    # tag-triggered publish refuses it after the tag is public).
    has_tag = _git(repo, "tag", "--list", f"v{version}").stdout.strip()
    target = f"v{version}^{{commit}}" if has_tag else "HEAD"
    commit = _git(repo, "rev-parse", target).stdout.strip()
    on_develop, why = _develop_ancestry(repo, commit)
    if on_develop is False:
        rep.failed.append(("develop ancestry", why))
        return rep
    if on_develop is None:
        rep.skipped.append(why)

    # 1. Ensure the tag exists locally.
    if not has_tag:
        if dry_run:
            rep.steps_run.append(f"would: git tag v{version}")
        else:
            r = _git(repo, "tag", f"v{version}")
            if r.returncode != 0:
                rep.failed.append(("git tag", r.stderr.strip()))
                return rep
            rep.steps_run.append(f"git tag v{version}")
    else:
        rep.skipped.append(f"tag v{version} already exists")

    # 2. Push only the requested tag, retaining the repository's Git hooks.
    # Explicitly disable followTags: a configured annotated-tag auto-push
    # must not publish an unrelated candidate alongside this release.
    refspec = f"refs/tags/v{version}:refs/tags/v{version}"
    push_step = f"git push --no-follow-tags origin {refspec}"
    if dry_run:
        rep.steps_run.append(f"would: {push_step}")
    else:
        r = _git(repo, "push", "--no-follow-tags", "origin", refspec)
        if r.returncode != 0:
            rep.failed.append((push_step, r.stderr.strip()))
            return rep
        rep.steps_run.append(push_step)

    # 3. If trigger is `release`, create the GH release (idempotent).
    if trigger == "release":
        slug = _gh_repo_slug(repo)
        if not slug:
            rep.failed.append(("gh release", "could not derive owner/repo slug"))
            return rep
        exists, why = _gh_release_exists(slug, version)
        if exists is None:
            rep.failed.append(("gh release view", why))
            return rep
        if exists:
            rep.skipped.append(f"gh release v{version} already exists")
        else:
            if dry_run:
                rep.steps_run.append(f"would: gh release create v{version}")
            else:
                args = [
                    "gh",
                    "release",
                    "create",
                    f"v{version}",
                    "-R",
                    slug,
                    "--title",
                    f"v{version}",
                ]
                if notes:
                    args += ["--notes", notes]
                else:
                    args += ["--generate-notes"]
                r = subprocess.run(args, capture_output=True, text=True)
                if r.returncode != 0:
                    rep.failed.append(("gh release create", r.stderr.strip()))
                else:
                    rep.steps_run.append(f"gh release create v{version}")
    else:
        rep.skipped.append(
            f"trigger={trigger}; tag-push alone fires the publish workflow"
        )

    # C7: emit a `released` card-event, but only when a real release
    # action happened (a fresh tag or a fresh GH release) — never on
    # dry-run, and never on an idempotent rerun that only hit `skipped`.
    if not dry_run and not rep.failed:
        real_signals = {f"git tag v{version}", f"gh release create v{version}"}
        if real_signals & set(rep.steps_run):
            _emit_released_event(rep, actor=actor, card_id=card_id, emit_fn=emit_fn)

    return rep


__all__ = ["PublishResult", "SYNC_DEVELOP_FIRST", "publish_release"]
