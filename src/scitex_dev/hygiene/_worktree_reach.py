#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Is a registered worktree GONE, or only not reachable from here?

``git worktree prune`` forgets every worktree whose folder it cannot see.
A folder can be out of sight and alive: it belongs to a container, or its
disk is not mounted right now. Forgetting such a worktree leaves it
without a repository, and a commit on its detached HEAD is held by
nothing any more.

Git offers no choice per entry, so one unreachable worktree switches the
prune off for the whole repository. The price is a dead record that stays
a while longer.
"""

from __future__ import annotations

import os
from pathlib import Path

from ._branch_gc_probe import run_git

__all__ = [
    "CONTAINER_GITDIR_PREFIXES",
    "gitdir_targets_container",
    "has_container_worktree",
    "prune_reachable",
    "unreachable_worktrees",
]

# Path prefixes that are container-local and must NEVER be interpreted by
# a host-side ``git worktree prune``. When a worktree is created from
# inside the agent container (``apptainer exec ... git worktree add ...``)
# its ``.git/worktrees/<name>/gitdir`` file records a container-rooted
# path like ``/work/<branch>/.git``. The host has no ``/work``, and git's
# "directory missing → dangling worktree" heuristic treats the LIVE
# container worktree as defunct (lead-learnings/19, 2026-06-13).
CONTAINER_GITDIR_PREFIXES: tuple[str, ...] = ("/work/",)


def gitdir_targets_container(gitdir_file: Path) -> bool:
    """True iff the worktree's recorded gitdir points at a container-only
    prefix (e.g. ``/work/<branch>/.git``).

    Defensive: any OSError reading the file → False.
    """
    try:
        recorded = gitdir_file.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return any(recorded.startswith(p) for p in CONTAINER_GITDIR_PREFIXES)


def has_container_worktree(repo: str) -> bool:
    """True iff ``<repo>/.git/worktrees/*/gitdir`` lists a container path."""
    registry = Path(repo) / ".git" / "worktrees"
    if not registry.is_dir():
        return False
    try:
        entries = list(registry.iterdir())
    except OSError:
        return False
    return any(
        entry.is_dir() and gitdir_targets_container(entry / "gitdir")
        for entry in entries
    )


def _folder_is_gone(folder: Path, main_root: Path) -> bool:
    """Was this missing folder DELETED, as far as can be seen from here?

    Yes only when the place it stood in is visible: its parent is there,
    and either lies in the repository's own folder or is on the same disk
    and holds something. An empty parent is what a mount point looks like
    while its disk is away.
    """
    parent = folder.parent
    try:
        if not parent.is_dir():
            return False
        if parent.resolve().is_relative_to(main_root.resolve()):
            return True
        same_disk = parent.stat().st_dev == main_root.stat().st_dev
        return same_disk and any(parent.iterdir())
    except OSError:
        return False


def unreachable_worktrees(repo: str | Path) -> tuple[str, ...] | None:
    """Registered worktrees that are out of sight but may be alive.

    ``None`` when the register itself could not be read. A locked entry is
    left out: git never prunes it.
    """
    ok, out = run_git(repo, "rev-parse", "--git-common-dir")
    if not ok or not out:
        return None
    common = Path(repo) / out
    registry = common / "worktrees"
    found: list[str] = []
    try:
        if not registry.is_dir():
            return ()
        for entry in sorted(registry.iterdir()):
            if not entry.is_dir() or (entry / "locked").exists():
                continue
            gitdir_file = entry / "gitdir"
            try:
                recorded = os.fsdecode(gitdir_file.read_bytes()).strip()
            except OSError:
                found.append(f"{entry.name} (its record cannot be read)")
                continue
            # A relative record counts from the entry's own folder.
            dot_git = Path(os.path.normpath(entry / recorded))
            if gitdir_targets_container(gitdir_file):
                found.append(str(dot_git.parent))
            elif not dot_git.exists() and not dot_git.parent.is_dir():
                if not _folder_is_gone(dot_git.parent, common.parent):
                    found.append(str(dot_git.parent))
    except OSError:
        return None
    return tuple(found)


def prune_reachable(repo: str | Path, *, dry_run: bool = False) -> tuple[bool, str]:
    """``git worktree prune``, unless it would forget a worktree that may live.

    Returns ``(ok, text)``. A prune that was left out is ``ok`` and says
    which worktrees were the reason; a prune that failed is not ``ok``.
    ``--verbose`` with ``merge_stderr`` because git otherwise reports
    nothing at all.
    """
    away = unreachable_worktrees(repo)
    if away is None:
        return False, "prune failed: the register of worktrees cannot be read"
    if away:
        return True, "not pruned, not reachable from here: " + ", ".join(away)
    args = ["worktree", "prune", "--verbose"] + (["--dry-run"] if dry_run else [])
    ok, out = run_git(repo, *args, merge_stderr=True)
    return ok, out if ok else f"prune failed: {out}"


# EOF
