#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""What a clone remembers of a branch, read from real reflogs."""

from __future__ import annotations

from pathlib import Path

from scitex_dev.branch_hygiene._history import (
    RefHistory,
    commits_of_bases,
    nothing_committed,
    ref_history,
)

from .conftest import ANCIENT_EPOCH, at, commit, run_git

LATER = ANCIENT_EPOCH + 5_000


def state_of(repo: Path, name: str) -> bool | None:
    """Was anything committed on the local branch ``name``?"""
    ref = f"refs/heads/{name}"
    sha = run_git(repo, "rev-parse", ref)
    return nothing_committed(sha, ref_history(repo, ref), commits_of_bases(repo))


def test_a_branch_dates_from_when_it_was_made_not_from_its_commit(repo: Path):
    # Arrange
    run_git(repo, "branch", "feat/late", "feat/unlanded", env=at(LATER))
    # Act
    history = ref_history(repo, "refs/heads/feat/late")
    # Assert
    assert history.created_epoch == LATER


def test_an_emptied_reflog_gives_no_age(repo: Path):
    # Arrange
    run_git(repo, "reflog", "expire", "--expire=now", "--all")
    # Act
    history = ref_history(repo, "refs/heads/feat/landed")
    # Assert
    assert history == RefHistory()


def test_a_branch_that_came_with_the_clone_is_as_old_as_the_clone(repo_with_origin):
    # Arrange
    _, origin = repo_with_origin
    clone = origin.parent / "clone"
    run_git(origin.parent, "clone", "-q", str(origin), str(clone), env=at(LATER))
    # Act
    history = ref_history(clone, "refs/remotes/origin/feat/landed")
    # Assert
    assert history.created_epoch == LATER


def test_a_clone_that_keeps_no_reflogs_gives_no_age(repo_with_origin):
    # Arrange
    _, origin = repo_with_origin
    clone = origin.parent / "clone"
    run_git(origin.parent, "clone", "-q", str(origin), str(clone), env=at(LATER))
    run_git(clone, "config", "core.logAllRefUpdates", "false")
    # Act
    history = ref_history(clone, "refs/remotes/origin/feat/landed")
    # Assert
    assert history.created_epoch is None


def test_a_branch_just_made_from_develop_has_nothing_committed(repo: Path):
    # Arrange
    run_git(repo, "branch", "feat/new")
    # Act
    answer = state_of(repo, "feat/new")
    # Assert
    assert answer is True


def test_a_branch_that_followed_develop_has_nothing_committed(repo: Path):
    # Arrange
    run_git(repo, "branch", "feat/follows", "main")
    run_git(repo, "checkout", "-q", "feat/follows")
    run_git(repo, "merge", "-q", "--ff-only", "develop")
    # Act
    answer = state_of(repo, "feat/follows")
    # Assert
    assert answer is True


def test_a_branch_landed_by_a_merge_commit_has_work_of_its_own(repo: Path):
    # Arrange
    # Act
    answer = state_of(repo, "feat/landed")
    # Assert
    assert answer is False


def test_a_branch_landed_by_a_fast_forward_has_work_of_its_own(repo: Path):
    # Arrange
    run_git(repo, "checkout", "-q", "-b", "feat/forward")
    (repo / "forward.txt").write_text("forward\n")
    commit(repo, "forward")
    run_git(repo, "checkout", "-q", "develop")
    run_git(repo, "merge", "-q", "--ff-only", "feat/forward")
    # Act
    answer = state_of(repo, "feat/forward")
    # Assert
    assert answer is False


def test_a_branch_rebased_and_fast_forwarded_has_work_of_its_own(repo: Path):
    # Arrange
    run_git(repo, "checkout", "-q", "feat/unlanded")
    run_git(repo, "rebase", "-q", "main")
    run_git(repo, "rebase", "-q", "develop")
    run_git(repo, "checkout", "-q", "develop")
    run_git(repo, "merge", "-q", "--ff-only", "feat/unlanded")
    # Act
    answer = state_of(repo, "feat/unlanded")
    # Assert
    assert answer is False


def test_without_the_bases_nobody_can_tell(repo: Path):
    # Arrange
    sha = run_git(repo, "rev-parse", "develop")
    # Act
    answer = nothing_committed(sha, RefHistory(), None)
    # Assert
    assert answer is None


# EOF
