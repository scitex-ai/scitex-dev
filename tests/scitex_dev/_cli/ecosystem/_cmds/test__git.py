"""``ecosystem clone|checkout|pull|install``: a preview changes nothing.

Real git repositories in a temporary folder. The installer is a program in
that folder which writes down that it was called.
"""

from __future__ import annotations

from ._sandbox import commit, git, invoke, make_repo, program


def test_checkout_dry_run_with_yes_stays_on_the_branch(tmp_path):
    # Arrange
    _origin, work = make_repo(tmp_path)
    git(work, "branch", "other")
    # Act
    invoke(work, "checkout", "other", "-p", "pkg-a", "--dry-run", "--yes")
    # Assert
    assert git(work, "branch", "--show-current") == "develop"


def test_checkout_yes_alone_switches_the_branch(tmp_path):
    # Arrange
    _origin, work = make_repo(tmp_path)
    git(work, "branch", "other")
    # Act
    invoke(work, "checkout", "other", "-p", "pkg-a", "--yes")
    # Assert
    assert git(work, "branch", "--show-current") == "other"


def _behind_origin(tmp_path):
    """A checkout one commit behind its origin; the commit it stands on."""
    _origin, work = make_repo(tmp_path)
    before = git(work, "rev-parse", "HEAD")
    commit(work, "newer.txt")
    git(work, "push", "-q")
    git(work, "reset", "-q", "--hard", before)
    return work, before


def test_pull_dry_run_with_yes_brings_no_commit(tmp_path):
    # Arrange
    work, before = _behind_origin(tmp_path)
    # Act
    invoke(work, "pull", "-p", "pkg-a", "--dry-run", "--yes")
    # Assert
    assert git(work, "rev-parse", "HEAD") == before


def test_pull_yes_alone_brings_the_commit(tmp_path):
    # Arrange
    work, before = _behind_origin(tmp_path)
    # Act
    invoke(work, "pull", "-p", "pkg-a", "--yes")
    # Assert
    assert git(work, "rev-parse", "HEAD") != before


def _clone(tmp_path, *flags):
    """Clone from the local origin, reached under its hosted address."""
    origin, work = make_repo(tmp_path)
    here = {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{origin}.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/example/pkg-a.git",
    }
    dest = tmp_path / "clones"
    argv = ["--dest", str(dest), "--https", "-p", "pkg-a", *flags]
    invoke(work, "clone", *argv, **here)
    return dest


def test_clone_dry_run_with_yes_makes_no_folder(tmp_path):
    # Arrange
    flags = ["--dry-run", "--yes"]
    # Act
    dest = _clone(tmp_path, *flags)
    # Assert
    assert not dest.exists()


def test_clone_yes_alone_clones(tmp_path):
    # Arrange
    flags = ["--yes"]
    # Act
    dest = _clone(tmp_path, *flags)
    # Assert
    assert (dest / "pkg-a" / "README.md").is_file()


def _install(tmp_path, *flags):
    """Install with a recording installer; the file it writes when called."""
    _origin, work = make_repo(tmp_path)
    (work / "pyproject.toml").write_text("[project]\nname = 'pkg-a'\n")
    called = tmp_path / "called"
    path = program(tmp_path, "uv", f'echo "$@" >> "{called}"\n')
    invoke(work, "install", "-p", "pkg-a", *flags, **path)
    return work, called


def test_install_dry_run_with_yes_does_not_call_the_installer(tmp_path):
    # Arrange
    flags = ["--dry-run", "--yes"]
    # Act
    _work, called = _install(tmp_path, *flags)
    # Assert
    assert not called.exists()


def test_install_yes_alone_calls_the_installer(tmp_path):
    # Arrange
    flags = ["--yes"]
    # Act
    _work, called = _install(tmp_path, *flags)
    # Assert
    assert called.exists()


def test_install_dry_run_leaves_the_link_to_an_environment(tmp_path):
    # Arrange
    work_venv = tmp_path / "pkg-a" / ".venv"
    work_venv.parent.mkdir()
    work_venv.symlink_to(tmp_path / "shared-venv")
    flags = ["--venv", "per-package", "--dry-run"]
    # Act
    _install(tmp_path, *flags)
    # Assert
    assert work_venv.is_symlink()
