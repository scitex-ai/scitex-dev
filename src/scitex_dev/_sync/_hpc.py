#!/usr/bin/env python3
"""The rsync command that copies a project to the host its tests run on."""

from __future__ import annotations

import os
import time

RSYNC_EXCLUDES = (
    ".git",
    "__pycache__",
    "*.pyc",
    ".eggs",
    "*.egg-info",
    "dist",
    "build",
    "docs/sphinx/_build",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "*_out",
    "GITIGNORED",
    ".pytest-hpc-output",
)


def rsync_command(source: str, destination: str) -> list[str]:
    """Build the command. It never loses a file of the destination.

    The destination is usually the checkout people work in on that host, so
    there is no ``--delete``: files that exist only there stay. A file that
    differs from the one sent is first kept below
    ``.pytest-hpc-output/replaced/<time>/``.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    kept = f".pytest-hpc-output/replaced/{stamp}-{os.getpid()}"
    # --checksum: only a file whose content differs is replaced, and kept.
    command = ["rsync", "-az", "--checksum", "--backup", f"--backup-dir={kept}"]
    for pattern in RSYNC_EXCLUDES:
        command += ["--exclude", pattern]
    return [*command, f"{source}/", f"{destination}/"]


# EOF
