"""Ecosystem package sync — local⇄remote propagation + tag pushes.

Module map:
- `_local`  — sync_all / sync_host / sync_local + ssh/rsync helpers
- `_remote` — pull_local / remote_commit / remote_diff (reverse direction)
- `_hpc`    — rsync command that copies a project to its test host
- `_own_stash` — set uncommitted edits aside for a pull, put exactly those back
- `_tags`   — sync_tags (push local v* tags to origin per package)
"""

from __future__ import annotations

from ._local import (  # noqa: F401 - the private names are used by _ecosystem
    _build_ssh_args,
    _build_sync_commands,
    _get_host_packages,
    failed_packages,
    sync_all,
    sync_host,
    sync_local,
)
from ._remote import pull_local, remote_commit, remote_diff
from ._tags import sync_tags

__all__ = [
    "failed_packages",
    "sync_all",
    "sync_host",
    "sync_local",
    "sync_tags",
    "pull_local",
    "remote_commit",
    "remote_diff",
]
