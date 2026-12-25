#!/usr/bin/env python3
"""Set a checkout's uncommitted edits aside for a pull, and put them back.

The stash is one list for the whole repository: every worktree and every
session shares it. ``git stash pop`` takes the top entry, whoever made it. So
each entry made here carries a tag of its own, is found by that tag, and is
taken back by its commit id. When there was nothing to set aside there is no
entry with the tag, and nothing is taken back.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

TAG_PREFIX = "scitex-sync-"


def new_tag() -> str:
    """Return a message no other stash entry has."""
    return TAG_PREFIX + uuid.uuid4().hex


# ---------------------------------------------------------------------------
# On another host: one shell command
# ---------------------------------------------------------------------------


def pull_command(tag: str) -> str:
    """Shell command: set edits aside, pull, put the edits back.

    It ends with 0 only when the pull worked AND the edits are back. In every
    other case stderr says where the edits are. The parentheses keep ``exit``
    and the variables inside, so it can be one step of an ``&&`` chain.
    """
    find = f"git stash list --format='%H %gs' | grep -F {tag} | cut -d' ' -f1"
    place = 'git stash list --format=%H | grep -nxF "$own" | cut -d: -f1'
    return (
        f"( git stash push -m {tag} || exit 1; "
        f"own=$({find}); "
        "git pull; rc=$?; "
        'if [ -z "$own" ]; then exit $rc; fi; '
        'if git stash apply -q "$own"; then '
        f"n=$({place}); "
        'if [ -n "$n" ]; then git stash drop -q "stash@{$((n-1))}"; fi; '
        "if [ $rc -ne 0 ]; then "
        'echo "The pull failed. The uncommitted edits are back in the checkout." >&2; '
        "fi; exit $rc; fi; "
        "git diff --name-only --diff-filter=U >&2; "
        'echo "The uncommitted edits could not be put back cleanly. '
        "They are kept in the stash as $own; "
        'after solving the conflict: git stash apply $own" >&2; '
        "exit 1 )"
    )


# ---------------------------------------------------------------------------
# On this machine
# ---------------------------------------------------------------------------


def _git(path: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def find_entry(path: Path, tag: str) -> str:
    """Return the commit id of the stash entry with ``tag``, or ``""``.

    Raises ``RuntimeError`` when the stash cannot be read: "not found" would
    then hide edits that were set aside.
    """
    listed = _git(path, "stash", "list", "--format=%H %gs")
    if listed.returncode != 0:
        raise RuntimeError(
            f"the stash could not be read ({listed.stderr.strip()}); uncommitted "
            f"edits, if there were any, are in the entry named {tag}"
        )
    for line in listed.stdout.splitlines():
        commit, _, subject = line.partition(" ")
        if tag in subject:
            return commit
    return ""


def put_back(path: Path, commit: str) -> str:
    """Apply the stash entry ``commit`` and drop it. Return ``""`` or the problem.

    The entry is dropped only after it was applied without a conflict.
    """
    try:
        applied = _git(path, "stash", "apply", "-q", commit)
        detail = "" if applied.returncode == 0 else applied.stderr.strip()
        worked = applied.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        worked, detail = False, str(exc)
    if not worked:
        return (
            f"the uncommitted edits could not be put back cleanly; they are kept "
            f"in the stash as {commit}; after solving the conflict: "
            f"git stash apply {commit}" + (f" ({detail})" if detail else "")
        )
    commits = _git(path, "stash", "list", "--format=%H").stdout.split()
    if commit in commits:
        _git(path, "stash", "drop", "-q", f"stash@{{{commits.index(commit)}}}")
    return ""


# EOF
