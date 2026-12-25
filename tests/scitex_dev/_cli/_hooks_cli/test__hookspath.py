"""Switching our hooks on must not switch somebody's own hooks off."""

import subprocess

import click
import pytest
from click.testing import CliRunner

from scitex_dev._cli._hooks_cli import register_hooks_commands
from scitex_dev._cli._hooks_cli._hookspath import hooks_going_silent

LEAVES = ["enable-pre-commit", "enable-pre-push"]


def _git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@t.invalid"]
    return subprocess.run(
        ["git", "-C", str(repo), *who, *args], capture_output=True, text=True
    )


@pytest.fixture
def cli():
    @click.group()
    def main():
        pass

    register_hooks_commands(main)
    return main


@pytest.fixture
def refusing_repo(tmp_path):
    """A repository whose own hook in .git/hooks refuses every commit."""
    _git(tmp_path, "init", "-q", "-b", "feature")
    hook = tmp_path / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    (tmp_path / "a.txt").write_text("a\n")
    _git(tmp_path, "add", "a.txt")
    return tmp_path


@pytest.mark.parametrize("leaf", LEAVES)
def test_the_own_hook_still_refuses_afterwards(refusing_repo, cli, leaf):
    # Arrange
    CliRunner().invoke(cli, ["hooks", leaf, "--target", str(refusing_repo)])
    # Act
    commit = _git(refusing_repo, "commit", "-m", "x")
    # Assert
    assert commit.returncode == 1


@pytest.mark.parametrize("leaf", LEAVES)
def test_refusing_leaves_nothing_behind(refusing_repo, cli, leaf):
    # Arrange
    args = ["hooks", leaf, "--target", str(refusing_repo)]
    # Act
    CliRunner().invoke(cli, args)
    # Assert
    assert not (refusing_repo / ".githooks").exists()


@pytest.mark.parametrize("leaf", LEAVES)
@pytest.mark.parametrize("options", [[], ["--force"], ["--dry-run"]])
def test_the_hook_is_named(refusing_repo, cli, leaf, options):
    # Arrange
    args = ["hooks", leaf, "--target", str(refusing_repo), *options]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert ".git/hooks/commit-msg" in result.output


def test_force_goes_on(refusing_repo, cli):
    # Arrange
    args = ["hooks", LEAVES[0], "--target", str(refusing_repo), "--force"]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert result.exit_code == 0


@pytest.mark.parametrize("mode,expected", [(0o755, 0), (0o644, 1)])
def test_only_a_copy_that_runs_replaces_the_hook(refusing_repo, mode, expected):
    # Arrange
    ours = refusing_repo / ".githooks"
    ours.mkdir()
    text = (refusing_repo / ".git" / "hooks" / "commit-msg").read_text()
    (ours / "commit-msg").write_text(text)
    (ours / "commit-msg").chmod(mode)
    # Act
    silent = hooks_going_silent(refusing_repo)
    # Assert
    assert len(silent) == expected


def test_samples_and_helpers_do_not_count(tmp_path):
    # Arrange
    _git(tmp_path, "init", "-q")
    folder = tmp_path / ".git" / "hooks"
    folder.mkdir(exist_ok=True)
    for name in ("pre-commit.sample", "helper.sh"):
        (folder / name).write_text("#!/bin/sh\n")
        (folder / name).chmod(0o755)
    # Act
    silent = hooks_going_silent(tmp_path)
    # Assert
    assert silent == []
