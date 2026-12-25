#!/usr/bin/env python3
"""State of a git checkout, where "could not check" never reads as "clean"."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

TIMEOUT_SECONDS = 5.0


def _git(path: Path, timeout: float, *args: str) -> tuple[str | None, str]:
    """``(output, "")``, or ``(None, reason)`` when git gave no answer."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        return None, f"git {args[0]} gave no answer within {timeout:g} s"
    except OSError as exc:
        return None, f"git {args[0]} did not start: {type(exc).__name__}"
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        fatal = [line for line in lines if line.startswith("fatal:")]
        reason = (fatal or lines or [f"exit code {result.returncode}"])[0]
        return None, f"git {args[0]}: {reason}"
    return result.stdout.strip(), ""


def get_git_status(
    path: Path, timeout: float = TIMEOUT_SECONDS
) -> dict[str, Any] | None:
    """Get git worktree status (dirty/clean, ahead/behind remote).

    Returns
    -------
    dict or None
        Keys: dirty (bool), ahead (int), behind (int), short_hash (str) and
        error (str). A value git gave no answer for is ``None``, never
        ``False`` or ``0``, and ``error`` says why. A branch without upstream
        has ``ahead`` and ``behind`` ``None`` and no error.
        Returns None if path doesn't exist or is not a git repo.
    """
    if not path.exists():
        return None

    porcelain, dirty_error = _git(path, timeout, "status", "--porcelain")
    if "not a git repository (or any" in dirty_error:
        return None
    short_hash, hash_error = _git(path, timeout, "rev-parse", "--short", "HEAD")
    counts, counts_error = _git(
        path, timeout, "rev-list", "--left-right", "--count", "HEAD...@{upstream}"
    )
    if "upstream" in counts_error:
        counts_error = ""
    ahead, behind = map(int, counts.split()) if counts else (None, None)
    reasons = [r for r in (dirty_error, hash_error, counts_error) if r]
    return {
        "dirty": None if porcelain is None else bool(porcelain),
        "ahead": ahead,
        "behind": behind,
        "short_hash": short_hash,
        "error": "; ".join(reasons) or None,
    }


# EOF
