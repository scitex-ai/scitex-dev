#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Non-CLI internals for `ecosystem update-branch-protection` / `unset-branch-protection`.

Split out of the former flat `_branch_protection.py` module (2026-07-11,
CLI-standardization audit pass §4b/§1f) so both command files can stay
comfortably under the repo's 512-line file cap after their CliHelp
conversion. This file intentionally groups EVERY function the two
commands call through a plain module-global name (``_gh_api``,
``_resolve_owner_repo``, ``_apply_one``, ...) in ONE module — the
behavioural test suite
(``tests/scitex_dev/_cli/ecosystem/_cmds/test__branch_protection.py``)
replaces ``_gh_api`` / ``_resolve_owner_repo`` with a real injection
seam via direct attribute assignment (PA-306 forbids mock-shaped
tests), which only works because every caller in this module resolves
those names from THIS module's globals at call time. Moving a helper
to a different module without keeping all its callers here would
silently break the seam (the patched attribute and the name the
caller actually reads would diverge).

Brand-wide GitHub branch-protection policy background: see the
`_update_cmd.py` module docstring for the full incident history (PR
#117 CI race) and policy table (lead msg a3c59d1a).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import List, Optional

import click

from ._keep import keep_current

# The full required-set ceiling. The actual required set per repo is the
# intersection of this ceiling with the repo's published workflow check
# names — repos that don't run, say, sphinx, don't get sphinx required.
DEFAULT_REQUIRED_CONTEXTS: List[str] = [
    "pytest-matrix-on-ubuntu-py3.11",
    "pytest-matrix-on-ubuntu-py3.12",
    "pytest-matrix-on-ubuntu-py3.13",
    "sphinx",
    "import-smoke-on-ubuntu-py3-12",
    "audit",
]


def _gh_api(method: str, endpoint: str, body: Optional[dict] = None) -> tuple[int, str]:
    """Invoke ``gh api`` with method + endpoint, optional JSON body.

    Returns ``(returncode, stdout_or_stderr_text)``. We delegate auth to
    ``gh`` rather than re-implementing GitHub OAuth.
    """
    if shutil.which("gh") is None:
        return 127, "gh CLI not on PATH; install gh and run `gh auth login`"
    argv = ["gh", "api", "--method", method, endpoint]
    if body is not None:
        argv += ["--input", "-"]
    proc = subprocess.run(
        argv,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
    )
    return proc.returncode, (proc.stdout if proc.returncode == 0 else proc.stderr)


class SettingsUnreadable(RuntimeError):
    """GitHub did not say what is set today, so nothing may be sent."""


def _read(endpoint: str, *, absent: str) -> Optional[dict]:
    """GET one JSON object; ``None`` when GitHub answers that it is absent.

    ``absent`` is GitHub's own sentence for that case. A bare "Not Found"
    is not enough: GitHub also says it when the login may not look.
    """
    rc, out = _gh_api("GET", endpoint)
    if rc != 0:
        if absent.lower() in out.lower():
            return None
        raise SettingsUnreadable(f"GET {endpoint} failed (rc={rc}): {out.strip()}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        raise SettingsUnreadable(f"GET {endpoint}: no JSON in the answer") from exc
    if not isinstance(data, dict):
        raise SettingsUnreadable(f"GET {endpoint}: unexpected answer")
    return data


def _branch_exists(owner_repo: str, branch: str) -> bool:
    """Whether `<owner_repo>` has the named branch live on origin."""
    endpoint = f"repos/{owner_repo}/branches/{branch}"
    return _read(endpoint, absent="Branch not found") is not None


def _current_protection(owner_repo: str, branch: str) -> dict:
    """What is set on ``branch`` today; empty when it is not protected."""
    endpoint = f"repos/{owner_repo}/branches/{branch}/protection"
    return _read(endpoint, absent="Branch not protected") or {}


def _list_published_check_names(owner_repo: str, ref: str = "develop") -> List[str]:
    """Return the actual check-run names published at the tip of ``ref``.

    v0.17.2 tried to derive contexts from workflow filenames (workflow
    ``tests`` → assume ``pytest-matrix-on-ubuntu-py3.11`` etc), which
    only worked when the filename happened to share a prefix with the
    check-run name. The dry-run on scitex-dev exposed it — only
    ``import-smoke-on-ubuntu-py3-12`` landed, the rest were dropped.

    The actual source of truth is GitHub's ``check-runs`` API on the
    branch tip: those are EXACTLY the strings the branch-protection PUT
    accepts as required contexts. If the repo hasn't run CI on this ref
    yet, or has no such ref, the list is empty and nothing NEW is required
    (safer than blocking on a context that doesn't yet exist). A failed
    question is not an empty list: it raises :class:`SettingsUnreadable`.
    """
    endpoint = f"repos/{owner_repo}/commits/{ref}/check-runs?per_page=100"
    data = _read(endpoint, absent="No commit found for SHA") or {}
    names = sorted({c.get("name", "") for c in data.get("check_runs", [])})
    return [n for n in names if n]


def _intersect_required(repo_contexts: List[str], ceiling: List[str]) -> List[str]:
    """Exact-match intersection: return ceiling members that the repo
    actually publishes as check-runs. The protection PUT will block any
    PR forever on a required context that never publishes, so this MUST
    be the strict intersection — no prefix/substring heuristic.
    """
    repo_set = set(repo_contexts)
    return [c for c in ceiling if c in repo_set]


def _policy_body(
    contexts: List[str],
    enforce_admins: bool,
) -> dict:
    """The protection JSON we PUT. Shape matches GitHub's
    ``PUT /repos/<owner>/<repo>/branches/<branch>/protection`` schema.
    """
    return {
        "required_status_checks": {
            "strict": False,
            "contexts": contexts,
        },
        "enforce_admins": enforce_admins,
        "required_pull_request_reviews": None,
        "restrictions": None,
        "required_linear_history": True,
        "allow_force_pushes": False,
        "allow_deletions": False,
    }


def _deletion_only_body() -> dict:
    """Minimal protection: make the branch un-deletable, nothing else.

    The baseline every `develop` should carry (clew incident 2026-06-17: an
    unprotected, freshly-recreated develop was auto-deleted when the
    develop→main release PR merged on a `deleteBranchOnMerge:true` repo,
    breaking the publish `sync-main` job). Deliberately sets NO
    `required_status_checks` and `enforce_admins:false` so CI's own direct
    push to develop (docs-HTML commit-back, version bumps) is NOT blocked —
    that is the tension the full policy creates. Required fields are sent as
    null per the GitHub protection schema.
    """
    return {
        "required_status_checks": None,
        "enforce_admins": False,
        "required_pull_request_reviews": None,
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    }


def _all_distributions() -> List[str]:
    """Every ECOSYSTEM distribution name (for fleet-wide rollout)."""
    from scitex_dev._ecosystem._core import ECOSYSTEM

    return list(ECOSYSTEM.keys())


def _is_deletion_protected(current: dict) -> bool:
    """True if the ``current`` settings forbid deletion.

    Used so the fleet-wide deletion-only baseline is IDEMPOTENT and
    NON-DOWNGRADING: a branch that already carries protection where
    ``allow_deletions`` is off already meets the baseline goal (un-deletable),
    so the rollout skips it rather than overwriting a possibly-stronger policy
    (e.g. a repo with required_status_checks) with the minimal one. No
    protection or deletions-enabled returns False → the baseline is applied.
    """
    allow_del = current.get("allow_deletions", {})
    # GitHub returns {"enabled": bool}; treat a missing/odd shape as not-safe.
    return allow_del.get("enabled") is False if isinstance(allow_del, dict) else False


def _resolve_owner_repo(distribution: str) -> Optional[str]:
    """Map a distribution name to the ``<owner>/<repo>`` ``gh api`` slug.

    Reads from the ECOSYSTEM registry so retired / renamed repos honour
    the central source of truth.
    """
    from scitex_dev._ecosystem._core import ECOSYSTEM

    info = ECOSYSTEM.get(distribution)
    if not info:
        return None
    return info.get("github_repo")


def _say(json_out: bool, record: dict, text: str, *, err: bool = False) -> None:
    """One result line: the record as JSON, or the text for people."""
    if json_out:
        click.echo(json.dumps(record))
    else:
        click.echo(text, err=err)


def _plan(
    owner_repo: str, targets: List[str], *, deletion_only: bool
) -> List[tuple[str, Optional[dict], str]]:
    """``(branch, body to PUT or None, reason to skip)`` for every target.

    Only reads. Raises :class:`SettingsUnreadable` when one answer is
    missing, so that no branch of the repository is written on half of the
    facts.
    """
    contexts: List[str] = []
    if not deletion_only:
        published = _list_published_check_names(owner_repo, ref="develop")
        contexts = _intersect_required(published, DEFAULT_REQUIRED_CONTEXTS)

    plan: List[tuple[str, Optional[dict], str]] = []
    for tgt in targets:
        if not _branch_exists(owner_repo, tgt):
            plan.append((tgt, None, "no-branch"))
            continue
        current = _current_protection(owner_repo, tgt)
        # Idempotent / non-downgrading baseline: if the branch is already
        # un-deletable, leave its (possibly stronger) policy untouched.
        if deletion_only and _is_deletion_protected(current):
            plan.append((tgt, None, "already-protected"))
            continue
        if deletion_only:
            body = _deletion_only_body()
        else:
            body = _policy_body(contexts, enforce_admins=(tgt == "develop"))
        body = keep_current(body, current, keep_switches=deletion_only)
        plan.append((tgt, body, ""))
    return plan


def _apply_one(
    distribution: str,
    targets: List[str],
    *,
    deletion_only: bool,
    execute: bool,
    json_out: bool,
) -> int:
    """Apply protection to one distribution's target branches.

    Returns an exit code (0 ok, 1 a PUT failed or the present settings could
    not be read, 2 unknown distribution). ``deletion_only`` uses the minimal
    un-deletable baseline (no required checks / enforce_admins) so CI pushes
    are not blocked; otherwise the full brand-wide policy, with required
    contexts computed live from the repo.
    """
    owner_repo = _resolve_owner_repo(distribution)
    if owner_repo is None:
        click.echo(f"error: '{distribution}' not in ECOSYSTEM", err=True)
        return 2

    try:
        plan = _plan(owner_repo, targets, deletion_only=deletion_only)
    except SettingsUnreadable as exc:
        _say(
            json_out,
            {"distribution": distribution, "action": "error", "reason": str(exc)},
            f"error  {distribution}: nothing was sent, because the present "
            f"settings cannot be read: {exc}",
            err=True,
        )
        return 1

    exit_code = 0
    for tgt, body, skip in plan:
        record = {"distribution": distribution, "branch": tgt}
        if body is None:
            missing = skip == "no-branch"
            _say(
                json_out,
                {**record, "action": "skip", "reason": skip},
                f"skip  {distribution}: branch '{tgt}' does not exist on origin"
                if missing
                else f"skip  {distribution}@{tgt}: already deletion-protected",
                err=missing,
            )
            continue
        if not execute:
            _say(
                json_out,
                {**record, "action": "dry-run", "body": body},
                f"DRY-RUN {distribution}@{tgt}: "
                f"PUT repos/{owner_repo}/branches/{tgt}/protection"
                + (" (deletion-only)" if deletion_only else ""),
            )
            continue
        rc, out = _gh_api("PUT", f"repos/{owner_repo}/branches/{tgt}/protection", body)
        if rc != 0:
            _say(
                json_out,
                {**record, "action": "error", "rc": rc, "stderr": out},
                f"error  {distribution}@{tgt}: PUT failed (rc={rc}): {out}",
                err=True,
            )
            exit_code = 1
            continue
        _say(
            json_out,
            {**record, "action": "set", "ok": True},
            f"ok    {distribution}@{tgt}: protection set",
        )
    return exit_code
