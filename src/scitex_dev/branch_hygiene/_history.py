#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBSERVATION: how old a branch is, and whether anything was committed on it.

A branch made a second ago is an ancestor of develop, exactly like one
that was merged a month ago. Ancestry cannot tell the two apart; the
branch's own reflog and develop's own line of commits can.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..hygiene._branch_gc_probe import run_git

__all__ = ["RefHistory", "commits_of_bases", "nothing_committed", "ref_history"]

#: The branches that work starts from.
BASE_NAMES = ("develop", "main", "master")

#: Reflog messages that mean "a commit was made here".
_COMMIT_MESSAGES = ("commit", "cherry-pick", "revert", "am:")


@dataclass(frozen=True)
class RefHistory:
    """What this clone remembers of one ref. ``None`` = not known."""

    created_epoch: float | None = None
    moved_epoch: float | None = None
    #: Commits that were made on this very ref, as opposed to reached by
    #: creating, resetting or fast-forwarding it.
    committed: frozenset[str] = frozenset()


def _epoch_of(selector: str) -> float | None:
    """``ref@{1234567890}`` -> the number."""
    _, _, tail = selector.rpartition("@{")
    try:
        return float(tail.rstrip("}"))
    except ValueError:
        return None


def _made_here(message: str, sha: str) -> bool:
    if message.startswith("rebase"):
        # "rebase (finish): refs/heads/x onto <sha>" with nothing of its
        # own on top ends on <sha> itself.
        return not message.endswith(sha)
    return message.startswith(_COMMIT_MESSAGES)


def _clone_epoch(repo: str | Path) -> float | None:
    """When this clone was made, or ``None`` when that is not certain."""
    ok, value = run_git(repo, "config", "--bool", "core.logAllRefUpdates")
    if ok and value == "false":
        return None
    ok, out = run_git(
        repo, "reflog", "show", "--date=unix", "--format=%gd%x09%gs", "HEAD"
    )
    if not ok or not out:
        return None
    selector, _, message = out.splitlines()[-1].partition("\t")
    return _epoch_of(selector) if message.startswith("clone:") else None


def ref_history(repo: str | Path, ref: str) -> RefHistory:
    """The reflog of the full ref name ``ref``.

    No reflog, or one that was emptied, means the age is NOT KNOWN. One
    case can still be dated: ``git clone`` writes the remote's branches
    without a reflog, so a remote branch without one was there when the
    clone was made.
    """
    ok, out = run_git(
        repo, "reflog", "show", "--date=unix", "--format=%H%x09%gd%x09%gs", ref
    )
    if ok and out:
        rows = [line.split("\t", 2) for line in out.splitlines()]
        rows = [row for row in rows if len(row) == 3]
        stamps = [_epoch_of(selector) for _, selector, _ in rows]
        known = [stamp for stamp in stamps if stamp is not None]
        if known:
            return RefHistory(
                created_epoch=stamps[-1],
                moved_epoch=max(known),
                committed=frozenset(
                    sha for sha, _, message in rows if _made_here(message, sha)
                ),
            )
    if ref.startswith("refs/remotes/"):
        logged, _ = run_git(repo, "reflog", "exists", ref)
        if not logged:
            return RefHistory(created_epoch=_clone_epoch(repo))
    return RefHistory()


def commits_of_bases(
    repo: str | Path, *, remote: str = "origin"
) -> frozenset[str] | None:
    """Every commit on the own line of develop, main and master.

    The own line is the first-parent one. A topic branch that landed by a
    merge commit is NOT on it; a branch that was just made from develop
    is. ``None`` when git did not answer.
    """
    patterns = [f"refs/heads/{name}" for name in BASE_NAMES]
    patterns += [f"refs/remotes/{remote}/{name}" for name in BASE_NAMES]
    ok, refs = run_git(repo, "for-each-ref", "--format=%(refname)", *patterns)
    if not ok:
        return None
    present = [ref for ref in refs.splitlines() if ref in patterns]
    if not present:
        return frozenset()
    ok, out = run_git(repo, "rev-list", "--first-parent", *present, "--")
    return frozenset(out.split()) if ok else None


def nothing_committed(
    sha: str, history: RefHistory, bases: frozenset[str] | None
) -> bool | None:
    """Is this branch still where it started? ``None`` = cannot tell.

    True when the tip is a commit of the base itself, unless the reflog
    shows that the commit was made on this branch: then it landed by a
    fast-forward.
    """
    if bases is None:
        return None
    return sha in bases and sha not in history.committed


# EOF
