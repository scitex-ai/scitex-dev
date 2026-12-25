#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Work that the sweep once destroyed, each case with real repositories.

Every test here looks at the WORK afterwards (a file, a commit) and not at
the wording of the report, so it says the same about any version of the
sweep.
"""

from __future__ import annotations

import os
from pathlib import Path

from scitex_dev.branch_hygiene import (
    SweepOutcome,
    exit_code_for,
    sweep_local,
    sweep_remote,
    sweep_repo,
)

from .conftest import (
    ANCIENT_EPOCH,
    FUTURE_NOW,
    at,
    commit,
    push_from_another_machine,
    run_git,
)


def no_prs(repo, state):
    """GitHub answered: no pull requests."""
    del repo, state
    return {}


def merged_pr(name: str, head: str):
    """GitHub answered: ``name`` had a pull request, merged at ``head``."""

    def lookup(repo, state):
        del repo
        return {name: (head,)} if state == "merged" else {}

    return lookup


def ignore(repo: Path, *patterns: str) -> None:
    """Commit a ``.gitignore`` on develop."""
    (repo / ".gitignore").write_text("".join(f"{p}\n" for p in patterns))
    commit(repo, "ignore", epoch=ANCIENT_EPOCH + 40)


def break_fetch(repo: Path, origin: Path) -> None:
    """Origin can be pushed to but not fetched from."""
    run_git(repo, "remote", "set-url", "origin", str(origin.parent / "nowhere.git"))
    run_git(repo, "remote", "set-url", "--push", "origin", str(origin))


# ------------------------------------------------------------------ #
# A branch that has just been started.                                #
# ------------------------------------------------------------------ #


def test_ignored_results_in_a_worktree_without_a_commit_survive(repo: Path):
    # Arrange
    ignore(repo, "results/")
    worktree = repo.parent / "wt-new"
    run_git(repo, "worktree", "add", "-q", str(worktree), "-b", "feat/new")
    (worktree / "results").mkdir()
    (worktree / "results" / "run.csv").write_text("8 hours of work\n")
    # Act
    sweep_repo(repo, execute=True, pr_heads=no_prs)
    # Assert
    assert (worktree / "results" / "run.csv").exists()


def test_an_old_branch_without_a_commit_of_its_own_survives(repo: Path):
    # Arrange
    run_git(repo, "branch", "feat/planned")
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert "feat/planned" in run_git(repo, "branch", "--list", "feat/planned")


def test_a_branch_merged_within_its_first_hour_survives(repo: Path):
    # Arrange
    start = FUTURE_NOW - 3600
    run_git(repo, "checkout", "-q", "-b", "feat/quick", env=at(start))
    (repo / "quick.txt").write_text("quick\n")
    commit(repo, "quick", epoch=int(start) + 60)
    run_git(repo, "checkout", "-q", "develop")
    run_git(repo, "merge", "-q", "--no-ff", "-m", "merge quick", "feat/quick")
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert "feat/quick" in run_git(repo, "branch", "--list", "feat/quick")


# ------------------------------------------------------------------ #
# What a finished worktree still holds.                               #
# ------------------------------------------------------------------ #


def test_ignored_results_in_a_finished_worktree_survive(repo: Path):
    # Arrange
    run_git(repo, "worktree", "add", "-q", str(repo.parent / "wt"), "feat/landed")
    worktree = repo.parent / "wt"
    (repo / ".git" / "info" / "exclude").write_text("results/\n")
    (worktree / "results").mkdir()
    (worktree / "results" / "run.csv").write_text("8 hours of work\n")
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert (worktree / "results" / "run.csv").exists()


def test_unsaved_work_in_a_worktree_inside_a_finished_one_survives(repo: Path):
    # Arrange
    (repo / ".git" / "info" / "exclude").write_text(".worktrees/\n")
    outer = repo.parent / "wt-outer"
    inner = outer / ".worktrees" / "inner"
    run_git(repo, "worktree", "add", "-q", str(outer), "feat/landed")
    run_git(repo, "worktree", "add", "-q", str(inner), "-b", "feat/inner")
    (inner / "new.py").write_text("unsaved\n")
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert (inner / "new.py").exists()


def test_the_worktree_that_holds_another_names_it(repo: Path):
    # Arrange
    outer = repo.parent / "wt-outer"
    inner = outer / "inner"
    run_git(repo, "worktree", "add", "-q", str(outer), "feat/landed")
    run_git(repo, "worktree", "add", "-q", str(inner), "-b", "feat/inner")
    # Act
    verdicts, _, _, _ = sweep_local(repo, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert str(inner) in str({v.name: v.to_dict() for v in verdicts}["feat/landed"])


def test_untracked_work_survives_when_git_is_told_not_to_show_it(repo: Path):
    # Arrange
    worktree = repo.parent / "wt"
    run_git(repo, "worktree", "add", "-q", str(worktree), "feat/landed")
    run_git(repo, "config", "status.showUntrackedFiles", "no")
    (worktree / "draft.txt").write_text("not added yet\n")
    os.utime(worktree / "draft.txt", (FUTURE_NOW, FUTURE_NOW))
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert (worktree / "draft.txt").exists()


def test_a_worktree_on_a_disk_that_is_away_still_works_when_it_is_back(repo: Path):
    # Arrange
    disk, away = repo.parent / "disk", repo.parent / "disk-away"
    worktree = disk / "wt"
    run_git(repo, "worktree", "add", "-q", "--detach", str(worktree))
    (worktree / "only-here.txt").write_text("on no branch\n")
    commit(worktree, "only here")
    disk.rename(away)
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    away.rename(disk)
    # Assert
    assert str(worktree) in run_git(repo, "worktree", "list", "--porcelain")


# ------------------------------------------------------------------ #
# A name that is used again after its pull request was merged.        #
# ------------------------------------------------------------------ #


def test_new_work_under_the_name_of_a_merged_pull_request_survives(repo: Path):
    # Arrange
    old_head = run_git(repo, "rev-parse", "feat/unlanded")
    run_git(repo, "checkout", "-q", "feat/unlanded")
    (repo / "again.txt").write_text("new work\n")
    commit(repo, "new work", epoch=int(FUTURE_NOW) - 60)
    run_git(repo, "checkout", "-q", "develop")
    lookup = merged_pr("feat/unlanded", old_head)
    # Act
    sweep_repo(repo, execute=True, now=FUTURE_NOW, pr_heads=lookup)
    # Assert
    assert "feat/unlanded" in run_git(repo, "branch", "--list", "feat/unlanded")


def test_new_work_under_a_merged_name_survives_on_origin(repo_with_origin):
    # Arrange
    repo, origin = repo_with_origin
    old_head = run_git(repo, "rev-parse", "feat/unlanded")
    run_git(repo, "checkout", "-q", "feat/unlanded")
    (repo / "again.txt").write_text("new work\n")
    commit(repo, "new work", epoch=int(FUTURE_NOW) - 60)
    run_git(repo, "push", "-q", "origin", "feat/unlanded")
    lookup = merged_pr("feat/unlanded", old_head)
    # Act
    sweep_remote(repo, execute=True, now=FUTURE_NOW, pr_heads=lookup)
    # Assert
    assert "feat/unlanded" in run_git(origin, "branch", "--list", "feat/unlanded")


# ------------------------------------------------------------------ #
# Origin is judged as it is, not as this clone remembers it.          #
# ------------------------------------------------------------------ #


def test_a_push_that_arrives_during_the_pass_survives(repo_with_origin):
    # Arrange
    repo, origin = repo_with_origin
    pushed = []

    def push_while_asked(repo, state):
        if state == "open":
            pushed.append(push_from_another_machine(origin, "feat/landed"))
        return {}

    # Act
    sweep_remote(repo, execute=True, now=FUTURE_NOW, pr_heads=push_while_asked)
    # Assert
    assert run_git(origin, "rev-parse", "refs/heads/feat/landed") == pushed[0]


def test_nothing_is_deleted_on_origin_when_the_fetch_fails(repo_with_origin):
    # Arrange
    repo, origin = repo_with_origin
    before = run_git(origin, "branch", "--list")
    break_fetch(repo, origin)
    # Act
    sweep_remote(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert run_git(origin, "branch", "--list") == before


def test_a_failed_fetch_gives_an_exit_code_that_is_not_zero(repo_with_origin):
    # Arrange
    repo, origin = repo_with_origin
    break_fetch(repo, origin)
    # Act
    result = sweep_repo(repo, do_local=False, do_remote=True, pr_heads=no_prs)
    # Assert
    assert exit_code_for(SweepOutcome(results=(result,))) == 2


def test_a_finished_branch_goes_from_origin_beside_a_tag_of_its_name(
    repo_with_origin,
):
    """The deletion still works, and says which of the two it means."""
    # Arrange
    repo, origin = repo_with_origin
    run_git(origin, "tag", "feat/landed", "develop")
    # Act
    sweep_remote(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert run_git(origin, "branch", "--list", "feat/landed") == ""


def test_a_branch_first_seen_a_moment_ago_survives_on_origin(repo_with_origin):
    """Old commits, but nobody knows how long the branch has been there."""
    # Arrange
    repo, origin = repo_with_origin
    run_git(origin, "branch", "feat/just-pushed", "feat/unlanded")
    run_git(repo, "fetch", "-q", "origin", env=at(FUTURE_NOW - 60))
    # Act
    sweep_remote(repo, execute=True, now=FUTURE_NOW, pr_heads=no_prs)
    # Assert
    assert "just-pushed" in run_git(origin, "branch", "--list", "feat/just-pushed")


# EOF
