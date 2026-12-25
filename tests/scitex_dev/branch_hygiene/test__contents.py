#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""What a worktree holds that git does not mention before deleting it."""

from __future__ import annotations

from pathlib import Path

import pytest
from scitex_dev.branch_hygiene._contents import (
    ignored_files,
    is_plain_cache,
    worktree_paths,
    worktrees_below,
)

from .conftest import run_git


@pytest.mark.parametrize(
    "entry", ["pkg/__pycache__/", "a/b.pyc", ".pytest_cache/", '"sp ace/m.pyc"']
)
def test_a_plain_cache_is_recognised(entry: str):
    # Arrange
    # Act
    answer = is_plain_cache(entry)
    # Assert
    assert answer is True


@pytest.mark.parametrize("entry", ["results/", ".env", ".venv/", "build/", "a.log"])
def test_anything_else_is_not_a_plain_cache(entry: str):
    # Arrange
    # Act
    answer = is_plain_cache(entry)
    # Assert
    assert answer is False


def test_a_result_beside_a_cache_is_found(repo: Path):
    """Git's default listing names only the folder that holds the two."""
    # Arrange
    (repo / ".git" / "info" / "exclude").write_text("__pycache__/\n*.csv\n")
    (repo / "run" / "__pycache__").mkdir(parents=True)
    (repo / "run" / "__pycache__" / "m.pyc").write_text("x")
    (repo / "run" / "out.csv").write_text("1\n")
    # Act
    found = ignored_files(repo)
    # Assert
    assert found == ("run/out.csv",)


def test_a_folder_git_cannot_read_gives_no_answer(tmp_path: Path):
    # Arrange
    # Act
    found = ignored_files(tmp_path / "absent")
    # Assert
    assert found is None


def test_a_detached_worktree_inside_another_is_found(repo: Path):
    # Arrange
    outer = repo.parent / "outer"
    inner = outer / "deep" / "inner"
    run_git(repo, "worktree", "add", "-q", str(outer), "feat/landed")
    run_git(repo, "worktree", "add", "-q", "--detach", str(inner))
    # Act
    found = worktrees_below(outer, worktree_paths(repo))
    # Assert
    assert found == (str(inner),)


def test_a_neighbour_with_a_longer_name_is_not_inside(tmp_path: Path):
    # Arrange
    registered = (str(tmp_path / "wt"), str(tmp_path / "wt-2"))
    # Act
    found = worktrees_below(tmp_path / "wt", registered)
    # Assert
    assert found == ()


# EOF
