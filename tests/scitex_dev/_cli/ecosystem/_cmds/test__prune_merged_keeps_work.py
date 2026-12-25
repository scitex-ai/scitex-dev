"""`scitex-dev ecosystem prune-merged`: what it must keep, and what it must say.

Real repositories, a real bare origin and a second real clone. `gh` and
`ssh` are small programs at the front of `PATH`, because no test may talk
to GitHub or to another machine.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from .test__prune_merged import _branches, _build_repo, _invoke_prune, _run_git

REMOTE = ["-p", "pkg-a", "--remote", "--apply", "--json"]


@pytest.fixture
def program(tmp_path: Path):
    """Put a shell script in front of `PATH` under a given name."""
    saved = os.environ["PATH"]
    folder = tmp_path / "bin"
    folder.mkdir()
    os.environ["PATH"] = f"{folder}{os.pathsep}{saved}"

    def write(name: str, body: str) -> None:
        (folder / name).write_text(f"#!/bin/sh\n{body}\n")
        (folder / name).chmod(0o755)

    yield write
    os.environ["PATH"] = saved


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "pkg-a"
    _build_repo(path)
    return path


@pytest.fixture
def origin(repo: Path, program) -> Path:
    """A bare origin with every branch; `gh` says that no PR is open."""
    path = repo.parent / "origin.git"
    path.mkdir()
    _run_git(path, "init", "-q", "--bare", "-b", "develop")
    _run_git(repo, "remote", "add", "origin", str(path))
    _run_git(repo, "push", "-q", "origin", "--all")
    program("gh", "echo '[]'")
    return path


def _commit_elsewhere(origin: Path) -> Path:
    """A second clone with one commit on feature/merged, not pushed yet."""
    clone = origin.parent / "other-machine"
    _run_git(
        origin.parent, "clone", "-q", "-b", "feature/merged", str(origin), str(clone)
    )
    _run_git(clone, "config", "user.email", "other@example.com")
    _run_git(clone, "config", "user.name", "Other")
    _run_git(clone, "commit", "-q", "--allow-empty", "-m", "work of another machine")
    return clone


def _break_fetch(repo: Path, origin: Path) -> None:
    """Origin can be pushed to but not fetched from."""
    _run_git(repo, "remote", "set-url", "origin", str(origin.parent / "nowhere.git"))
    _run_git(repo, "remote", "set-url", "--push", "origin", str(origin))


def test_a_branch_nothing_was_committed_on_survives(repo: Path):
    # Arrange
    _run_git(repo, "branch", "feature/new")
    # Act
    _invoke_prune(["-p", "pkg-a", "--apply"], repo=repo)
    # Assert
    assert "feature/new" in _branches(repo)


def test_a_branch_that_stays_says_why(repo: Path):
    # Arrange
    _run_git(repo, "branch", "feature/new")
    # Act
    result = _invoke_prune(["-p", "pkg-a"], repo=repo)
    # Assert
    assert "nothing-committed-yet" in result.output


def test_a_branch_merged_within_its_first_hour_survives(repo: Path):
    # Arrange
    now = f"{int(time.time())} +0000"
    _run_git(repo, "checkout", "-q", "-b", "feature/quick", date=now)
    _run_git(repo, "commit", "-q", "--allow-empty", "-m", "quick", date=now)
    _run_git(repo, "checkout", "-q", "develop")
    _run_git(repo, "merge", "-q", "--no-ff", "-m", "merge quick", "feature/quick")
    # Act
    _invoke_prune(["-p", "pkg-a", "--apply"], repo=repo)
    # Assert
    assert "feature/quick" in _branches(repo)


def test_a_push_since_the_last_fetch_survives(repo: Path, origin: Path):
    # Arrange
    clone = _commit_elsewhere(origin)
    _run_git(clone, "push", "-q", "origin", "feature/merged")
    # Act
    _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert "feature/merged" in _branches(origin)


def test_a_push_that_arrives_during_the_pass_survives(
    repo: Path, origin: Path, program
):
    """`gh` is asked after the judgement; the push arrives while it answers."""
    # Arrange
    clone = _commit_elsewhere(origin)
    program("gh", f"git -C '{clone}' push -q origin feature/merged\necho '[]'")
    # Act
    _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert "feature/merged" in _branches(origin)


def test_nothing_is_deleted_on_origin_when_the_fetch_fails(repo: Path, origin: Path):
    # Arrange
    _break_fetch(repo, origin)
    # Act
    _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert "feature/merged" in _branches(origin)


def test_a_failed_fetch_gives_exit_code_1(repo: Path, origin: Path):
    # Arrange
    _break_fetch(repo, origin)
    # Act
    result = _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert result.exit_code == 1


def test_a_deletion_that_origin_refuses_gives_exit_code_1(repo: Path, origin: Path):
    # Arrange
    _run_git(origin, "config", "receive.denyDeletes", "true")
    # Act
    result = _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert result.exit_code == 1


def test_a_merged_branch_goes_from_origin_beside_a_tag_of_its_name(
    repo: Path, origin: Path
):
    """The deletion still works, and says which of the two it means."""
    # Arrange
    _run_git(origin, "tag", "feature/merged", "develop")
    # Act
    _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert "feature/merged" not in " ".join(_branches(origin))


def test_an_unanswered_question_about_pull_requests_is_not_called_open(
    repo: Path, origin: Path, program
):
    # Arrange
    program("gh", "exit 4")
    # Act
    result = _invoke_prune(REMOTE, repo=repo)
    # Assert
    assert "cannot tell whether a PR is open" in result.output


def test_a_failed_deletion_on_another_host_is_shown(repo: Path, program):
    # Arrange
    entry = {"branch": "feature/x", "action": "failed", "reason": "cannot lock ref"}
    report = {"results": [{"package": "p", "local": [entry], "remote": []}]}
    program("ssh", f"echo '{json.dumps(report)}'\nexit 1")
    # Act
    result = _invoke_prune(["--host", "made-up-host", "--apply"], repo=repo)
    # Assert
    assert "FAILED: cannot lock ref" in result.output


# EOF
