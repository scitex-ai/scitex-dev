#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBSERVATION: what a worktree holds that ``git worktree remove`` ignores.

Git refuses to remove a tree with uncommitted work, and says nothing
about two other things it deletes with the folder: files matched by
``.gitignore`` (results, an ``.env``), and other worktrees that stand
inside this one.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..hygiene._branch_gc_probe import run_git

__all__ = ["ignored_files", "is_plain_cache", "worktree_paths", "worktrees_below"]

#: Folders that the tool that made them makes again, unasked. A virtual
#: environment or a build folder is NOT here: people put things in them.
CACHE_FOLDERS = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)
CACHE_SUFFIXES = (".pyc", ".pyo", ".egg-info")


def is_plain_cache(entry: str) -> bool:
    """``pkg/__pycache__/`` and ``x.pyc`` are; ``results/`` is not."""
    parts = entry.strip('"').rstrip("/").split("/")
    if any(part in CACHE_FOLDERS for part in parts):
        return True
    return parts[-1].endswith(CACHE_SUFFIXES)


def ignored_files(path: str | Path) -> tuple[str, ...] | None:
    """Ignored entries below ``path`` that are not plain caches.

    ``--ignored=matching`` names what the ignore rule matched. The default
    form names a whole folder once everything in it is ignored, which
    hides a cache next to a result. ``None`` when git did not answer.
    """
    ok, out = run_git(
        path,
        "status",
        "--porcelain",
        "--ignored=matching",
        "--untracked-files=normal",
    )
    if not ok:
        return None
    entries = (line[3:] for line in out.splitlines() if line.startswith("!! "))
    return tuple(entry for entry in entries if not is_plain_cache(entry))


def worktree_paths(repo: str | Path) -> tuple[str, ...] | None:
    """Every registered worktree, detached ones too. ``None`` = not read."""
    ok, out = run_git(repo, "worktree", "list", "--porcelain")
    if not ok:
        return None
    prefix = "worktree "
    return tuple(
        line[len(prefix) :] for line in out.splitlines() if line.startswith(prefix)
    )


def worktrees_below(
    path: str | Path, registered: tuple[str, ...] | None
) -> tuple[str, ...] | None:
    """The registered worktrees that stand inside ``path``."""
    if registered is None:
        return None
    top = Path(os.path.realpath(path))
    return tuple(
        other for other in registered if top in Path(os.path.realpath(other)).parents
    )


# EOF
