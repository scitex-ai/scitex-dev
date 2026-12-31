#!/usr/bin/env python3
# Timestamp: 2026-02-14
# File: scitex_dev/rename/config.py

"""Configuration dataclasses for bulk rename operations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RenameConfig:
    """Configuration for bulk rename operations."""

    pattern: str
    replacement: str
    directory: str = "."
    dry_run: bool = True
    regex: bool = False
    django_safe: bool = True
    create_backup: bool = False
    # Scope filtering
    scope: str = ""  # Glob pattern for file names (e.g., "README.md", "*.py")
    recursive: bool = True  # Recurse into subdirectories
    # PATH-level filtering
    # Optional extension allow-list; empty = every file. Text vs binary is
    # decided by content (NUL bytes, UTF-8), not by extension.
    path_includes: str = ""
    path_excludes: str = (
        "__pycache__,staticfiles,node_modules,.git,venv,.venv,.worktrees"
    )
    path_must_excludes: str = ".old,old,legacy,archive,backup,.backup,migrations"
    # Files larger than this are not inspected; they are reported as skipped.
    max_file_bytes: int = 10 * 1024 * 1024
    # SRC-level filtering
    src_excludes: str = "db_table=,related_name=,table=,name=,old_name=,new_name="
    src_must_excludes: str = ""
    extra_excludes: list[str] = field(default_factory=list)
    skip_ids: list[str] = field(default_factory=list)
    use_sudo: bool = False


@dataclass
class RenameResult:
    """Result of a bulk rename operation."""

    dry_run: bool
    pattern: str
    replacement: str
    directory: str
    contents: list[dict[str, Any]]
    symlink_targets: list[dict[str, Any]]
    symlink_names: list[dict[str, Any]]
    file_names: list[dict[str, Any]]
    dir_names: list[dict[str, Any]]
    summary: dict[str, Any]
    collisions: list[dict[str, Any]] = field(default_factory=list)
    permission_errors: list[dict[str, str]] = field(default_factory=list)
    # Paths not edited and why: excluded / unreadable / too_large / binary /
    # not_utf8 / link_outside (a link to a place outside the directory).
    # Never silent: counts are also in summary["skipped_by_reason"].
    skipped: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None


# EOF
