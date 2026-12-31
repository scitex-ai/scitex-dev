"""What ``worktree-gc`` has to know before it lets git delete a worktree."""

from __future__ import annotations

import os
import time

from ...branch_hygiene._contents import ignored_files, worktree_paths, worktrees_below
from ...branch_hygiene._decide import worktree_hold
from ...hygiene._branch_gc_probe import run_git

__all__ = ["newest_change", "what_goes_with_it"]


def newest_change(path: str, stop_at: float) -> float:
    """The newest mtime at any depth; returns at once when one is >= ``stop_at``.

    Raises ``OSError`` for a folder that cannot be read: what is not seen
    must not count as old.
    """

    def _raise(exc: OSError) -> None:
        raise exc

    newest = os.lstat(path).st_mtime
    for dirpath, dirnames, filenames in os.walk(path, onerror=_raise):
        for name in (*dirnames, *filenames):
            try:
                newest = max(newest, os.lstat(os.path.join(dirpath, name)).st_mtime)
            except FileNotFoundError:
                return time.time()  # deleted while we look: somebody works here
            if newest >= stop_at:
                return newest
    return newest


def what_goes_with_it(repo: str, path: str) -> str | None:
    """What git would delete with this worktree without saying so."""
    hold = worktree_hold(
        worktrees_below(path, worktree_paths(repo)), ignored_files(path)
    )
    if hold:
        return f"{hold[0]}: {hold[1]}"
    ok, commits = run_git(
        path, "rev-list", "-1", "HEAD", "--not", "--branches", "--remotes", "--tags"
    )
    if not ok:
        return "cannot tell whether its commits exist elsewhere"
    if commits.strip():
        return f"commit {commits.strip()[:12]} is on no branch, tag or remote"
    return None
