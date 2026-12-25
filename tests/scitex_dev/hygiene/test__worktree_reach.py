#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gone, or only out of sight? Asked of real worktrees."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from scitex_dev.hygiene._worktree_reach import (
    prune_reachable,
    unreachable_worktrees,
)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=T", "-c", "user.email=t@x", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def main_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "develop")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    return repo


def add(repo: Path, path: Path) -> Path:
    git(repo, "worktree", "add", "-q", "--detach", str(path))
    return path


def test_a_worktree_whose_disk_is_away_is_unreachable(main_repo: Path):
    # Arrange
    worktree = add(main_repo, main_repo.parent / "disk" / "wt")
    (main_repo.parent / "disk").rename(main_repo.parent / "away")
    # Act
    away = unreachable_worktrees(main_repo)
    # Assert
    assert away == (str(worktree),)


def test_an_empty_mount_point_counts_as_a_disk_that_is_away(main_repo: Path):
    # Arrange
    worktree = add(main_repo, main_repo.parent / "disk" / "wt")
    (main_repo.parent / "disk").rename(main_repo.parent / "away")
    (main_repo.parent / "disk").mkdir()
    # Act
    away = unreachable_worktrees(main_repo)
    # Assert
    assert away == (str(worktree),)


def test_a_worktree_of_a_container_is_unreachable(main_repo: Path):
    # Arrange
    add(main_repo, main_repo / ".worktrees" / "wt")
    record = main_repo / ".git" / "worktrees" / "wt" / "gitdir"
    record.write_text("/work/.worktrees/wt/.git\n")
    # Act
    away = unreachable_worktrees(main_repo)
    # Assert
    assert away == ("/work/.worktrees/wt",)


def test_a_worktree_deleted_inside_the_repository_is_gone(main_repo: Path):
    # Arrange
    shutil.rmtree(add(main_repo, main_repo / ".worktrees" / "wt"))
    # Act
    away = unreachable_worktrees(main_repo)
    # Assert
    assert away == ()


def test_a_deleted_worktree_is_still_pruned(main_repo: Path):
    # Arrange
    shutil.rmtree(add(main_repo, main_repo / ".worktrees" / "wt"))
    # Act
    prune_reachable(main_repo)
    # Assert
    assert ".worktrees/wt" not in git(main_repo, "worktree", "list", "--porcelain")


def test_a_prune_that_was_left_out_names_the_reason(main_repo: Path):
    # Arrange
    worktree = add(main_repo, main_repo.parent / "disk" / "wt")
    (main_repo.parent / "disk").rename(main_repo.parent / "away")
    # Act
    _, text = prune_reachable(main_repo)
    # Assert
    assert str(worktree) in text


def test_a_register_that_cannot_be_read_is_a_failure(tmp_path: Path):
    # Arrange
    # Act
    ok, _ = prune_reachable(tmp_path / "absent")
    # Assert
    assert ok is False


# EOF
