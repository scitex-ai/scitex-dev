"""A stored audit result belongs to exactly the committed state."""

import subprocess

import pytest

from scitex_dev._cli.audit._cache import target_fingerprint


def _git(repo, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    return subprocess.run(
        ["git", "-C", str(repo), *identity, *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("*.log\n")
    (tmp_path / "a.py").write_text("x = 1\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "a")
    return tmp_path


def test_a_clean_checkout_has_its_commit(repo):
    # Arrange
    expected = _git(repo, "rev-parse", "HEAD")
    # Act
    fingerprint = target_fingerprint(repo)
    # Assert
    assert fingerprint == expected


@pytest.mark.parametrize("name", ["a.py", "new.py"])
def test_a_changed_or_new_file_has_no_stored_result(repo, name):
    # Arrange
    (repo / name).write_text("x = 2\n")
    # Act
    fingerprint = target_fingerprint(repo)
    # Assert
    assert fingerprint is None


def test_an_ignored_file_changes_nothing(repo):
    # Arrange
    (repo / "run.log").write_text("x\n")
    # Act
    fingerprint = target_fingerprint(repo)
    # Assert
    assert fingerprint is not None


def test_a_folder_without_git_has_no_stored_result(tmp_path):
    # Arrange
    folder = tmp_path / "plain"
    folder.mkdir()
    # Act
    fingerprint = target_fingerprint(folder)
    # Assert
    assert fingerprint is None
