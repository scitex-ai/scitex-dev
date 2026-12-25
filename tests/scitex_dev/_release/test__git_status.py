"""get_git_status: what could not be checked never reads as clean."""

from __future__ import annotations

import subprocess

import pytest

from scitex_dev._release._git_status import get_git_status
from scitex_dev._release.versions import _determine_status


def _git(path, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(
        ["git", "-C", str(path), *identity, *args], check=True, capture_output=True
    )


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q")
    _git(path, "commit", "-q", "--allow-empty", "-m", "first")
    return path


@pytest.fixture
def damaged(tmp_path):
    path = tmp_path / "damaged"
    path.mkdir()
    (path / ".git").write_text(f"gitdir: {tmp_path}/gone\n")
    return path


def test_a_clean_repository_without_upstream_has_no_error(repo):
    # Arrange
    # Act
    status = get_git_status(repo)
    # Assert
    assert (status["dirty"], status["ahead"], status["error"]) == (False, None, None)


def test_a_new_file_makes_the_repository_dirty(repo):
    # Arrange
    (repo / "new.txt").write_text("x")
    # Act
    status = get_git_status(repo)
    # Assert
    assert status["dirty"] is True


def test_commits_are_counted_against_the_upstream(repo, tmp_path):
    # Arrange
    _git(tmp_path, "clone", "-q", str(repo), str(tmp_path / "clone"))
    _git(tmp_path / "clone", "commit", "-q", "--allow-empty", "-m", "second")
    # Act
    status = get_git_status(tmp_path / "clone")
    # Assert
    assert (status["ahead"], status["behind"]) == (1, 0)


def test_no_answer_in_time_is_not_clean(repo):
    # Arrange
    # Act
    status = get_git_status(repo, timeout=1e-6)
    # Assert
    assert (status["dirty"], "no answer within" in status["error"]) == (None, True)


def test_a_damaged_repository_is_not_clean(damaged):
    # Arrange
    # Act
    status = get_git_status(damaged)
    # Assert
    assert (status["dirty"], bool(status["error"])) == (None, True)


def test_a_folder_outside_git_has_no_status(tmp_path):
    # Arrange
    # Act
    status = get_git_status(tmp_path)
    # Assert
    assert status is None


def test_an_unchecked_repository_is_an_issue_of_the_package(damaged):
    # Arrange
    info = {"local": {"pyproject_toml": "1.0.0"}, "git": get_git_status(damaged)}
    # Act
    status, issues = _determine_status(info)
    # Assert
    assert (status, issues[0].split(":")[0]) == ("mismatch", "git state not checked")
