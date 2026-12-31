#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ecosystem `sync` — bring every local checkout's `develop` current (ff-only).

The WRITE companion to the read-only `validate-sync`. The ecosystem runs on
editable installs that import the working tree, but `origin/develop` advances on
its own (CI commits docs-HTML / version bumps back), so a checkout silently
serves stale code until someone pulls (the Spartan runner was found 145 commits
behind). This command closes that "self-pull" leg of the feedback loop.

Safety rails (so the operator's un-pushed work is NEVER clobbered):
  * develop-only   — only touches the `develop` branch; a checkout on any other
                     branch is reported `off-develop` and skipped.
  * ff-only        — `git merge --ff-only`; a diverged develop is reported and
                     skipped, never force-updated.
  * skip-dirty     — a checkout with uncommitted changes is reported `dirty` and
                     skipped (no `git pull` over local edits).
Per package it fetches `origin develop`, then ff-merges. `--dry-run` previews
without fetching or merging.
"""

from __future__ import annotations

import click

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand
from ._sync_helpers import git, parse_package_filter, resolve_repo, selected_packages

from ...._core.streams import render_rich


#: What :func:`git` returns here when the command itself failed.
_FAILED = "__FAIL__"


def _is_dirty(repo) -> bool:
    """True if the checkout has uncommitted tracked changes (staged or not).

    True as well when git cannot say: such a checkout is left alone.
    """
    return bool(
        git(repo, "status", "--porcelain", "--untracked-files=no", default=_FAILED)
    )


def _sync_one(pkg: str, info: dict, *, dry_run: bool) -> dict:
    """Bring one checkout's develop current (ff-only); never clobber local work.

    Returns a row: {package, action, behind, detail}. ``action`` ∈
    missing / off-develop / dirty / unreachable / diverged / synced / pulled /
    would-pull.
    """
    repo = resolve_repo(pkg, info)
    if not repo.is_dir():
        return {"package": pkg, "action": "missing", "behind": 0, "detail": str(repo)}

    branch = git(repo, "branch", "--show-current")
    if branch != "develop":
        return {
            "package": pkg,
            "action": "off-develop",
            "behind": 0,
            "detail": f"on {branch or '(detached)'}",
        }

    if _is_dirty(repo):
        return {
            "package": pkg,
            "action": "dirty",
            "behind": 0,
            "detail": "uncommitted changes, or git status failed",
        }

    # Refresh origin/develop. In dry-run we still fetch (read-only network) so
    # the behind-count is accurate; only the merge is withheld.
    # Without a fetch the last known origin/develop says nothing about today.
    if git(repo, "fetch", "origin", "develop", default=_FAILED, timeout=120) == _FAILED:
        return {
            "package": pkg,
            "action": "unreachable",
            "behind": 0,
            "detail": "origin/develop could not be fetched",
        }
    local = git(repo, "rev-parse", "refs/heads/develop")
    remote = git(repo, "rev-parse", "refs/remotes/origin/develop")
    if not remote:
        return {
            "package": pkg,
            "action": "missing",
            "behind": 0,
            "detail": "no origin/develop",
        }
    if local == remote:
        return {"package": pkg, "action": "synced", "behind": 0, "detail": ""}

    # Count how far behind, and detect divergence (local commits not on origin).
    behind = git(repo, "rev-list", "--count", f"{local}..{remote}", default="0")
    ahead = git(repo, "rev-list", "--count", f"{remote}..{local}", default="0")
    try:
        n_behind, n_ahead = int(behind), int(ahead)
    except ValueError:
        n_behind, n_ahead = 0, 0
    if n_ahead:
        return {
            "package": pkg,
            "action": "diverged",
            "behind": n_behind,
            "detail": f"{n_ahead} local commit(s) not on origin — ff-only refuses",
        }

    if dry_run:
        return {
            "package": pkg,
            "action": "would-pull",
            "behind": n_behind,
            "detail": "",
        }

    # The only mutation: a fast-forward. Cannot lose work (no merge commit, no
    # rebase); fails loudly if it somehow can't ff (treated as diverged).
    out = git(
        repo, "merge", "--ff-only", "refs/remotes/origin/develop", default=_FAILED
    )
    if out == _FAILED:
        return {
            "package": pkg,
            "action": "diverged",
            "behind": n_behind,
            "detail": "ff-only merge refused",
        }
    return {"package": pkg, "action": "pulled", "behind": n_behind, "detail": ""}


def _shell_emit(pkg: str) -> None:
    """Emit a ``pulled`` card-event for ``pkg`` via the scitex-todo CLI.

    Decoupled by SHELLING OUT (no import of scitex-todo) so a slow/absent
    consumer can't hang or break the sweep. Best-effort: if scitex-todo isn't
    on PATH or the emit fails, the sync is unaffected. ``pulled`` is default-
    quiet (the dispatcher no-ops without a card_id), so this is a recorded,
    non-notifying signal — exactly the auto-pull C8 contract.
    """
    import subprocess

    try:
        subprocess.run(
            ["scitex-todo", "emit-event", "--type", "pulled",
             "--repo", pkg, "--actor", "scitex-dev"],
            check=False,
            capture_output=True,
        )
    except OSError:
        pass  # scitex-todo not installed / not on PATH — never fail the sync


def _emit_pulled_events(rows, *, emit_fn=None) -> None:
    """Fire a ``pulled`` event for each repo that ACTUALLY fast-forwarded.

    Only ``action == "pulled"`` rows advance (a real ff-merge); ``synced`` /
    ``would-pull`` / skipped rows emit nothing, so no-op pulls stay quiet.
    ``emit_fn`` is the injection seam for tests (default = real shell-out).
    """
    emit = emit_fn or _shell_emit
    for row in rows:
        if row.get("action") == "pulled":
            emit(row["package"])


_ACTION_STYLE = {
    "pulled": ("green", "pulled"),
    "would-pull": ("cyan", "would-pull"),
    "synced": ("green", "✓ synced"),
    "off-develop": ("yellow", "off-develop"),
    "dirty": ("yellow", "dirty (skipped)"),
    "diverged": ("red", "diverged (skipped)"),
    "missing": ("red", "missing"),
    "unreachable": ("red", "origin not reached"),
}


def register(ecosystem):
    @ecosystem.command(
        "sync",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Fast-forward every local checkout's develop to origin (self-pull).",
            description=(
                "For each ecosystem clone on `develop` with a clean "
                "tree, fetch and `merge --ff-only origin/develop`. "
                "Off-develop, dirty, or diverged checkouts are reported "
                "and skipped — never clobbered. Read-only preview by "
                "default; pass --yes/-y to perform the merges. Default "
                "is a read-only preview; safe by construction even when "
                "applying: develop-only, ff-only, skips dirty checkouts "
                "— your un-pushed work is never touched. See "
                "`validate-sync` for the cross-host view.",
            ),
            examples=(
                Example("{prog} ecosystem sync", "Preview (dry-run)."),
                Example("{prog} ecosystem sync --yes", "ff-pull develop everywhere."),
                Example(
                    "{prog} ecosystem sync -p scitex-io -y",
                    "One package, execute.",
                ),
                Example("{prog} ecosystem sync --json | jq", "Structured JSON output."),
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
        "--execute",
        "-y",
        "--yes",
        "execute",
        is_flag=True,
        help="Actually fast-forward (mutating). Without this, previews only: "
        "still fetches to count, but merges nothing.",
    )
    @click.option(
        "--dry-run",
        is_flag=True,
        help="Force preview even with --yes (no merge). Preview is also the "
        "default when --yes is omitted.",
    )
    @click.option("--json", "as_json", is_flag=True, help="Emit structured JSON rows.")
    def ecosystem_sync(package, execute, dry_run, as_json):
        import json as _json

        # Preview unless explicitly executing; an explicit --dry-run always wins.
        dry_run = dry_run or not execute
        pkg_filter = parse_package_filter(package)
        items = selected_packages(pkg_filter)
        rows = [_sync_one(pkg, info, dry_run=dry_run) for pkg, info in items]

        # C8: emit a card-event for each repo that actually fast-forwarded.
        # Only on real execution (dry-run yields would-pull, never pulled).
        if not dry_run:
            _emit_pulled_events(rows)

        if as_json:
            click.echo(
                _json.dumps({"dry_run": dry_run, "rows": rows}, indent=2, default=str)
            )
            return

        _render(rows, dry_run)

    def _render(rows, dry_run):
        from rich.table import Table

        table = Table(show_header=True, header_style="bold")
        table.add_column("package")
        table.add_column("action")
        table.add_column("behind")
        table.add_column("detail")
        n_pulled = n_skipped = 0
        for row in rows:
            color, label = _ACTION_STYLE.get(row["action"], ("white", row["action"]))
            if row["action"] in ("pulled", "would-pull"):
                n_pulled += 1
            elif row["action"] != "synced":
                n_skipped += 1
            behind = str(row["behind"]) if row["behind"] else "-"
            table.add_row(
                row["package"],
                f"[{color}]{label}[/{color}]",
                behind,
                row["detail"] or "",
            )
        render_rich(table, __name__)
        verb = "would pull" if dry_run else "pulled"
        render_rich(
            f"[bold]{n_pulled}[/bold] {verb}, [bold]{n_skipped}[/bold] skipped "
            f"(dirty/off-develop/diverged/missing/origin not reached).",
            __name__,
        )
