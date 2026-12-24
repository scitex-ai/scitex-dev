#!/usr/bin/env python3
# Timestamp: 2026-02-14
# File: scitex_dev/rename/filters.py

"""Filtering logic for bulk rename operations (PATH and SRC level).

Files are selected by path filters and by content (NUL bytes, UTF-8), never by
an extension allow-list. Ripgrep, when available, only narrows which files are
read; every file the scan does not edit is reported with a reason.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .config import RenameConfig

_RG_PATH: str | None = shutil.which("rg")


def parse_csv_config(value: str) -> list[str]:
    """Parse comma-separated config string into list."""
    return [v.strip() for v in value.split(",") if v.strip()]


def _relative(path: Path, root: Path | None) -> Path:
    if root is None:
        return path
    try:
        return path.relative_to(root)
    except ValueError:
        return path


def should_exclude_path(
    path: Path, config: RenameConfig, root: Path | str | None = None
) -> bool:
    """Check if a path should be excluded based on config.

    With ``root``, only the part of ``path`` below ``root`` is checked, so a
    root that itself lives under e.g. ``archive/`` is not excluded wholesale.
    """
    rel = _relative(path, Path(root) if root is not None else None)
    parts = rel.parts

    # Must-excludes (strongest) - exact directory name match
    for exc in parse_csv_config(config.path_must_excludes):
        if exc in parts:
            return True

    # Standard excludes - exact directory name match
    for exc in parse_csv_config(config.path_excludes):
        if exc in parts:
            return True

    # Extra excludes from user - substring match
    rel_str = str(rel)
    for exc in config.extra_excludes:
        if exc in rel_str:
            return True

    return False


def matches_include_extensions(path: Path, config: RenameConfig) -> bool:
    """Check if file extension matches include list (empty list = all files)."""
    includes = parse_csv_config(config.path_includes)
    if not includes:
        return True

    suffix = path.suffix.lstrip(".")
    name = path.name

    for inc in includes:
        if suffix == inc:
            return True
        if inc.startswith(".") and name.startswith(inc):
            return True
        if "*" in inc and fnmatch.fnmatch(name, inc):
            return True

    return False


def matches_scope(path: Path, config: RenameConfig, root: Path | None = None) -> bool:
    """Check if a file matches the scope glob pattern.

    A scope without ``/`` matches the file name; one with ``/`` matches the
    path relative to ``root``.
    """
    if not config.scope:
        return True
    if "/" in config.scope:
        return fnmatch.fnmatch(_relative(path, root).as_posix(), config.scope)
    return fnmatch.fnmatch(path.name, config.scope)


def _skip(path: Path, reason: str, detail: str = "") -> dict[str, str]:
    entry = {"path": str(path), "reason": reason}
    if detail:
        entry["detail"] = detail
    return entry


@dataclass
class FileScan:
    """Files selected by a scan, plus everything it did not look into."""

    files: list[Path] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)


def git_ignored_paths(root: Path) -> set[Path]:
    """Paths under ``root`` that git ignores (ignored dirs collapsed).

    Empty when ``root`` is not inside a git work tree. Gitignored files are
    not edited because ``git checkout`` could not revert them.
    """
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "--others",
                "--ignored",
                "--exclude-standard",
                "--directory",
                "-z",
                "--",
                ".",
            ],
            capture_output=True,
            timeout=120,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return set()
    if proc.returncode != 0:
        return set()
    return {
        root / entry.rstrip("/")
        for entry in proc.stdout.decode("utf-8", errors="surrogateescape").split("\0")
        if entry
    }


def walk_files(directory: str, config: RenameConfig) -> FileScan:
    """List regular files under ``directory`` that pass the path filters.

    Hidden files and directories are included; no extension allow-list
    applies. Pruned paths are recorded in ``skipped``: configured excludes
    (``excluded``), paths git ignores (``gitignored``) and unreadable
    directories (``unreadable``). Symlinks are left to the symlink steps.
    """
    root = Path(directory)
    scan = FileScan()
    ignored = git_ignored_paths(root)

    def _on_error(err: OSError) -> None:
        scan.skipped.append(
            _skip(Path(err.filename or directory), "unreadable", err.strerror or "")
        )

    for dirpath, dirnames, filenames in os.walk(root, onerror=_on_error):
        here = Path(dirpath)
        kept = []
        for name in sorted(dirnames):
            sub = here / name
            if sub.is_symlink():
                continue
            if should_exclude_path(sub, config, root):
                scan.skipped.append(_skip(sub, "excluded"))
                continue
            if sub in ignored:
                scan.skipped.append(_skip(sub, "gitignored"))
                continue
            kept.append(name)
        dirnames[:] = kept if config.recursive else []

        for name in sorted(filenames):
            path = here / name
            if path.is_symlink():
                continue
            if should_exclude_path(path, config, root):
                scan.skipped.append(_skip(path, "excluded"))
                continue
            if path in ignored:
                scan.skipped.append(_skip(path, "gitignored"))
                continue
            if config.scope:
                if not matches_scope(path, config, root):
                    continue
            elif not matches_include_extensions(path, config):
                continue
            scan.files.append(path)

    scan.files.sort()
    return scan


def _rg_find_content_matches(directory: str, config: RenameConfig) -> set[Path] | None:
    """Use ripgrep to list files whose bytes contain the pattern.

    Returns None when ripgrep is unavailable or fails. The command is fully
    pinned: ``--no-config`` (a user ``RIPGREP_CONFIG_PATH`` must not change
    what a rename sees), ``--hidden --no-ignore`` (dot-dirs are searched;
    ignore rules are applied once, by walk_files), ``--text`` (binary and
    non-UTF-8 hits are returned so they can be reported, not dropped),
    ``--null`` (a file name may hold a line break) and ``-e`` (a pattern
    starting with ``-`` is not an option).
    """
    if not _RG_PATH:
        return None

    cmd = [
        _RG_PATH,
        "--no-config",
        "--files-with-matches",
        "--null",
        "--no-messages",
        "--hidden",
        "--no-ignore",
        "--text",
        "--case-sensitive",
    ]
    if not config.recursive:
        cmd += ["--max-depth", "1"]
    if config.regex:
        cmd += ["--multiline", "--multiline-dotall"]
    else:
        cmd += ["--fixed-strings"]
    # Pruning only: the authoritative filter is walk_files().
    for exc in parse_csv_config(config.path_excludes) + parse_csv_config(
        config.path_must_excludes
    ):
        cmd += ["--glob", f"!{exc}"]
    cmd += ["-e", config.pattern, "--", directory]

    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=300, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode > 1:  # 1 = no matches (ok), >1 = error
        return None
    return {Path(os.fsdecode(name)) for name in proc.stdout.split(b"\0") if name}


def _text_contains(text: str, config: RenameConfig) -> bool:
    if config.regex:
        return re.search(config.pattern, text, re.DOTALL) is not None
    return config.pattern in text


def scan_content(directory: str, config: RenameConfig) -> FileScan:
    """Find UTF-8 text files containing the pattern; report what was skipped.

    Any file name or extension qualifies. A file is skipped, and listed in
    ``skipped`` with its reason, when it lies under an excluded path
    (``excluded``), is ignored by git (``gitignored``), cannot be read (``unreadable``), is larger than
    ``config.max_file_bytes`` (``too_large``, reported whether or not it
    matches, because it was not inspected), or contains the pattern but has a
    NUL byte (``binary``) or is not valid UTF-8 (``not_utf8``).
    """
    walked = walk_files(directory, config)
    scan = FileScan(skipped=list(walked.skipped))
    hits = _rg_find_content_matches(directory, config)

    for path in walked.files:
        try:
            size = path.stat().st_size
        except OSError as exc:
            scan.skipped.append(_skip(path, "unreadable", exc.strerror or ""))
            continue
        if size > config.max_file_bytes:
            scan.skipped.append(
                _skip(path, "too_large", f"{size} > {config.max_file_bytes} bytes")
            )
            continue
        if hits is not None and path not in hits:
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            scan.skipped.append(_skip(path, "unreadable", exc.strerror or ""))
            continue
        if not _text_contains(data.decode("utf-8", errors="replace"), config):
            continue
        if b"\x00" in data:
            scan.skipped.append(_skip(path, "binary", "contains NUL bytes"))
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            scan.skipped.append(_skip(path, "not_utf8", str(exc)))
            continue
        scan.files.append(path)

    return scan


def find_matching_files(
    directory: str, config: RenameConfig, need_content_match: bool = False
) -> list[Path]:
    """Find files matching the filtering criteria.

    Without ``need_content_match``: every regular file passing the path
    filters (for file-name renames). With it: the UTF-8 text files whose
    content contains the pattern (see :func:`scan_content` for what is
    skipped and reported).
    """
    if need_content_match:
        return scan_content(directory, config).files
    return walk_files(directory, config).files


def summarize_skipped(skipped: list[dict[str, str]]) -> dict[str, int]:
    """Count skipped entries per reason, keys sorted."""
    counts: dict[str, int] = {}
    for entry in skipped:
        counts[entry["reason"]] = counts.get(entry["reason"], 0) + 1
    return dict(sorted(counts.items()))


def is_django_protected_line(line: str, pattern: str) -> bool:
    """Check if a line should be protected in Django-safe mode."""
    if re.search(r"db_table\s*=\s*['\"]", line):
        return True
    if re.search(r"(old_name|new_name)\s*=\s*['\"]", line):
        return True
    if re.search(r"related_name\s*=\s*['\"]", line):
        return True
    if re.search(r"objects\s*=\s*.*Manager", line):
        return True
    settings_patterns = (
        "INSTALLED_APPS",
        "DATABASES",
        "CACHES",
        "SECRET_KEY",
        "DEBUG",
        "ALLOWED_HOSTS",
        "MIDDLEWARE",
        "TEMPLATES",
    )
    stripped = line.lstrip()
    for sp in settings_patterns:
        if stripped.startswith(sp):
            return True
    if re.search(r"(django|Django).*\d+\.\d+", line):
        return True
    return False


def is_src_excluded(line: str, config: RenameConfig) -> bool:
    """Check if a line matches SRC-level exclusion patterns."""
    for exc in parse_csv_config(config.src_must_excludes):
        if exc in line:
            return True
    for exc in parse_csv_config(config.src_excludes):
        if exc in line:
            return True
    return False


# EOF
