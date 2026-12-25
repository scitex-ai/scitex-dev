#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The pull-request listing, and what a merged pull request proves."""

from __future__ import annotations

import json
from pathlib import Path

from scitex_dev.branch_hygiene import _probe

from .conftest import run_git


def test_every_head_commit_of_a_name_used_twice_is_kept():
    # Arrange
    rows = [
        {"headRefName": "fix/ci", "headRefOid": "aaa"},
        {"headRefName": "fix/ci", "headRefOid": "bbb"},
    ]
    # Act
    heads = _probe.parse_pr_heads(json.dumps(rows))
    # Assert
    assert heads == {"fix/ci": ("aaa", "bbb")}


def test_a_reply_that_is_no_listing_is_no_answer():
    # Arrange
    text = '{"message": "rate limited"}'
    # Act
    heads = _probe.parse_pr_heads(text)
    # Assert
    assert heads is None


def test_a_pull_request_speaks_for_a_tip_it_contains(repo: Path):
    """The branch was left one commit behind what was merged."""
    # Arrange
    head = run_git(repo, "rev-parse", "feat/unlanded")
    tip = run_git(repo, "rev-parse", "feat/unlanded~1")
    # Act
    answer = _probe.is_contained(repo, tip, head)
    # Assert
    assert answer is True


def test_a_head_that_is_not_in_this_clone_proves_nothing(repo: Path):
    # Arrange
    tip = run_git(repo, "rev-parse", "feat/unlanded")
    # Act
    answer = _probe.is_contained(repo, tip, "1" * 40)
    # Assert
    assert answer is False


def test_a_deletion_without_a_judged_commit_is_refused(repo_with_origin):
    # Arrange
    repo, _ = repo_with_origin
    # Act
    deleted, _ = _probe.delete_remote_branch(repo, "feat/landed", "")
    # Assert
    assert deleted is False


# EOF
