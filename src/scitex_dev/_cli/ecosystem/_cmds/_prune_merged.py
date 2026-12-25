#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ecosystem `prune-merged` — list/delete branches merged into develop.

Routine hygiene: topic branches that have already landed on `develop`
accumulate in every clone (scitex-dev had 11 stale, scitex-agent-
container 27). This enumerates them per package and, with `--apply`,
safe-deletes them (`git branch -d`, never `-D`).

HARD safety rails:
  * dry-run is the DEFAULT; --apply is required to mutate.
  * develop / main / master and the currently-checked-out branch are
    never touched.
  * `git branch -d` (merged-only safe delete) — never force.
  * a branch nothing was committed on yet, or that was first seen here
    less than --max-age-hours ago, stays: to ancestry it looks merged.
  * --remote only deletes branches merged into origin/develop and never
    one with an open PR (checked via `gh pr list --head`). Origin is
    fetched first, and a branch is deleted only while it still is at the
    commit that was judged. When the fetch fails, nothing is deleted there.
  * a deletion or a fetch that failed is reported and gives exit code 1.
"""

from __future__ import annotations

import click

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand
from ....branch_hygiene import (
    DEFAULT_MAX_AGE_HOURS,
    KEEP_PROTECTED,
    PROTECTED_EXACT,
    BranchFacts,
    classify,
)
from ....branch_hygiene import _probe
from ....branch_hygiene._history import (
    commits_of_bases,
    nothing_committed,
    ref_history,
)
from ._sync_helpers import (
    PROTECTED_BRANCHES,
    parse_package_filter,
    resolve_repo,
    run_remote_json,
    selected_packages,
)


def _merged_branches(repo, *, remote: str, max_age_hours: float):
    """``(entries, error)`` for the merged branches of one side.

    ``remote`` is "" for the local side. Each entry carries the judged
    commit, and a reason when the branch stays although it is merged.
    Protected branches are left out.
    """
    import time

    if remote:
        prefix, base = f"refs/remotes/{remote}/", f"refs/remotes/{remote}/develop"
        ok, rows, error = _probe.list_remote_rows(repo, remote=remote)
    else:
        prefix, base = "refs/heads/", "refs/heads/develop"
        ok, rows, error = _probe.list_local_rows(repo)
    if not ok:
        return [], f"cannot list the branches: {error}"
    if _probe.head_sha(repo, base) is None:
        return [], ""
    merged = _probe.merged_names(repo, base, pattern=prefix)
    if merged is None:
        return [], "cannot list the merged branches"
    if remote:
        merged = {name.removeprefix(f"{remote}/") for name in merged}
    bases = commits_of_bases(repo, remote=remote or "origin")
    entries = []
    for name, sha, stamp in rows:
        if name not in merged:
            continue
        history = ref_history(repo, prefix + name)
        verdict = classify(
            BranchFacts(
                name=name,
                sha=sha,
                last_commit_epoch=stamp,
                created_epoch=history.created_epoch,
                nothing_committed=nothing_committed(sha, history, bases),
                merged=True,
                has_open_pr=False,
            ),
            now=time.time(),
            max_age_hours=max_age_hours,
            protected=PROTECTED_BRANCHES | PROTECTED_EXACT,
        )
        if verdict.reason == KEEP_PROTECTED:
            continue
        kept = "" if verdict.drop else f"{verdict.reason}: {verdict.detail}"
        entries.append(
            {
                "branch": name,
                "sha": sha,
                "action": "skipped" if kept else "would-delete",
                "reason": kept,
            }
        )
    return entries, ""


def _has_open_pr(repo, branch: str) -> bool | None:
    """True if an open GitHub PR targets `branch` as its head.

    Uses `gh pr list --head <branch> --state open`. `None` when gh did
    not answer: the caller keeps the branch and says that nobody knows.
    """
    import json as _json
    import subprocess

    try:
        proc = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--head",
                branch,
                "--state",
                "open",
                "--json",
                "number",
            ],
            cwd=str(repo),
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        data = _json.loads(proc.stdout or "[]")
    except _json.JSONDecodeError:
        return None
    return bool(data)


def _delete_local(repo, branch: str, sha: str) -> tuple[bool, str]:
    """`git branch -d <branch>` (safe). Returns (deleted, reason)."""
    if _probe.head_sha(repo, f"refs/heads/{branch}") != sha:
        return False, "the branch moved while it was being judged"
    ok, detail = _probe.run_git(repo, "branch", "-d", branch)
    return (True, "deleted") if ok else (False, detail or "git branch -d failed")


def _apply(entry: dict, delete) -> None:
    """Run ``delete`` for one entry and write down what came of it."""
    ok, reason = delete()
    entry["action"] = "deleted" if ok else "failed"
    entry["reason"] = reason


def _prune_local(repo, result: dict, *, apply: bool, max_age_hours: float) -> None:
    entries, error = _merged_branches(repo, remote="", max_age_hours=max_age_hours)
    held = _probe.worktree_map(repo)
    if held is None:
        entries, error = [], error or "cannot read the list of worktrees"
    if error:
        result["errors"].append(f"local: {error}")
    for entry in entries:
        path, is_primary = held.get(entry["branch"], ("", False))
        if is_primary:
            continue
        result["local"].append(entry)
        if entry["action"] == "skipped":
            continue
        if path:
            entry["action"] = "skipped"
            entry["reason"] = f"checked out in the worktree {path}"
        elif apply:
            _apply(entry, lambda e=entry: _delete_local(repo, e["branch"], e["sha"]))


def _prune_remote(repo, result: dict, *, apply: bool, max_age_hours: float) -> None:
    if _probe.has_remote(repo) is False:
        return
    fetched, detail = _probe.fetch_prune(repo)
    if not fetched:
        result["errors"].append(
            f"fetch from origin failed, nothing was deleted there: {detail}"
        )
        return
    entries, error = _merged_branches(
        repo, remote="origin", max_age_hours=max_age_hours
    )
    if error:
        result["errors"].append(f"origin: {error}")
    for entry in entries:
        result["remote"].append(entry)
        if entry["action"] == "skipped":
            continue
        open_pr = _has_open_pr(repo, entry["branch"])
        if open_pr is not False:
            entry["action"] = "skipped"
            entry["reason"] = (
                "open PR" if open_pr else "cannot tell whether a PR is open"
            )
        elif apply:
            _apply(
                entry,
                lambda e=entry: _probe.delete_remote_branch(
                    repo, e["branch"], e["sha"]
                ),
            )


def _prune_one(
    pkg: str, info: dict, *, apply: bool, remote: bool, max_age_hours: float
) -> dict:
    """Compute (and optionally apply) the prune plan for one package."""
    repo = resolve_repo(pkg, info)
    result: dict = {
        "package": pkg,
        "exists": repo.is_dir(),
        "local": [],
        "remote": [],
        "errors": [],
    }
    if not result["exists"]:
        return result
    _prune_local(repo, result, apply=apply, max_age_hours=max_age_hours)
    if remote:
        _prune_remote(repo, result, apply=apply, max_age_hours=max_age_hours)
    return result


def _exit_code(payload: dict) -> int:
    """1 when a deletion, a fetch or a reading of a repository failed."""
    for result in payload.get("results", []):
        entries = result.get("local", []) + result.get("remote", [])
        if result.get("errors") or any(e["action"] == "failed" for e in entries):
            return 1
    return 0


def register(ecosystem):
    @ecosystem.command(
        "prune-merged",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="List (and with --apply delete) branches merged into develop.",
            description=(
                "Default = dry-run: prints what WOULD be deleted, "
                "grouped by package, with a total. --apply safe-deletes "
                "(never -D). --remote extends to origin-merged branches "
                "(open-PR branches skipped). Safety: dry-run is the "
                "DEFAULT; --apply required to mutate; develop/main/"
                "master + the checked-out branch are NEVER touched; "
                "only `git branch -d` (merged-safe) is used; a remote "
                "branch with an open PR is always skipped. A branch that "
                "nothing was committed on yet, or that was first seen here "
                "less than --max-age-hours ago, stays. --remote fetches "
                "first and deletes only the commit that was judged; when "
                "the fetch fails, nothing is deleted on origin. Exit code "
                "1 when a deletion or a fetch failed.",
            ),
            examples=(
                Example("{prog} ecosystem prune-merged", "Dry-run, all packages."),
                Example("{prog} ecosystem prune-merged -p scitex-dev", "Dry-run, one package."),
                Example("{prog} ecosystem prune-merged --apply", "Delete local merged branches."),
                Example("{prog} ecosystem prune-merged --remote", "Also list remote."),
                Example(
                    "{prog} ecosystem prune-merged --apply --remote",
                    "Delete local and remote.",
                ),
                Example(
                    "{prog} ecosystem prune-merged -h spartan --apply",
                    "Prune on a remote host.",
                ),
            ),
        ),
    )
    @click.option(
        "--package",
        "-p",
        multiple=True,
        help="Limit to specific packages (comma-separated or repeat the flag; "
        "'all' = every package).",
    )
    @click.option(
        "--apply",
        "do_apply",
        is_flag=True,
        help="Actually delete (default is dry-run). Uses safe `git branch -d`.",
    )
    @click.option(
        "--remote",
        "do_remote",
        is_flag=True,
        help="Also list/delete branches merged into origin/develop (skips "
        "any with an open PR).",
    )
    @click.option(
        "--host",
        "-h",
        "host",
        default=None,
        help="Run the prune on a remote host over ssh (dry-run there too "
        "unless --apply).",
    )
    @click.option(
        "--max-age-hours",
        "max_age_hours",
        type=float,
        default=None,
        help="Keep branches younger than this many hours (default 24).",
    )
    @click.option("--json", "as_json", is_flag=True, help="Emit structured JSON.")
    def ecosystem_prune_merged(
        package, do_apply, do_remote, host, max_age_hours, as_json
    ):
        import json as _json
        import sys as _sys

        # --host: delegate the whole prune to the remote scitex-dev and
        # forward its JSON. The remote applies the same dry-run/apply
        # semantics (we pass --apply/--remote/-p straight through).
        if host:
            remote_argv = ["ecosystem", "prune-merged", "--json"]
            if do_apply:
                remote_argv.append("--apply")
            if do_remote:
                remote_argv.append("--remote")
            for p in package:
                remote_argv.extend(["-p", p])
            if max_age_hours is not None:
                remote_argv.extend(["--max-age-hours", str(max_age_hours)])
            rc, out, err = run_remote_json(host, remote_argv)
            try:
                payload = _json.loads(out)
            except _json.JSONDecodeError:
                raise click.ClickException(
                    f"remote prune-merged on {host} exited {rc} without a "
                    f"readable report: {(err or out).strip()[:500]}"
                )
            if as_json:
                click.echo(out.strip())
            else:
                _render(payload, do_apply, do_remote, host=host)
            _sys.exit(rc or _exit_code(payload))

        pkg_filter = parse_package_filter(package)
        items = selected_packages(pkg_filter)

        results = [
            _prune_one(
                pkg,
                info,
                apply=do_apply,
                remote=do_remote,
                max_age_hours=(
                    DEFAULT_MAX_AGE_HOURS if max_age_hours is None else max_age_hours
                ),
            )
            for pkg, info in items
        ]
        payload = {"apply": do_apply, "remote": do_remote, "results": results}

        if as_json:
            click.echo(_json.dumps(payload, indent=2, default=str))
        else:
            _render(payload, do_apply, do_remote, host=None)
        _sys.exit(_exit_code(payload))

    def _render(payload, do_apply, do_remote, *, host):
        results = payload.get("results", [])
        total_local = 0
        total_remote = 0
        loc = f" on {host}" if host else ""
        verb = "Deleted" if do_apply else "Would delete"

        for res in results:
            pkg = res.get("package", "?")
            if not res.get("exists", True):
                continue
            local = res.get("local", [])
            remote = res.get("remote", []) if do_remote else []
            errors = res.get("errors", [])
            if not local and not remote and not errors:
                continue
            click.echo(f"{pkg}:")
            for error in errors:
                click.echo(f"  ERROR: {error}")
            for entry in local:
                total_local += (
                    1 if entry["action"] in ("would-delete", "deleted") else 0
                )
                _echo_entry(entry, scope="local")
            for entry in remote:
                total_remote += (
                    1 if entry["action"] in ("would-delete", "deleted") else 0
                )
                _echo_entry(entry, scope="remote")

        parts = [f"{total_local} local"]
        if do_remote:
            parts.append(f"{total_remote} remote")
        click.echo("")
        click.echo(
            f"{verb}{loc}: {', '.join(parts)} merged branch(es) across "
            f"{len(results)} package(s).",
            err=True,
        )
        if not do_apply:
            click.echo("Re-run with --apply to delete.", err=True)

    def _echo_entry(entry, *, scope):
        action = entry["action"]
        reason = entry.get("reason") or ""
        mark = {"deleted": "✓", "would-delete": "·", "skipped": "✗"}.get(action, "?")
        tag = "remote " if scope == "remote" else ""
        suffix = f"  ({reason})" if reason and action != "deleted" else ""
        if action == "failed":
            suffix = f"  FAILED: {reason}"
        click.echo(f"  {mark} {tag}{entry['branch']}{suffix}")
