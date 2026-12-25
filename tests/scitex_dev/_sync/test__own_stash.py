#!/usr/bin/env python3
"""Sync takes back its own stash entry, never the entry of another session.

Real git, made-up repositories. ``ssh`` is a small stand-in program that runs
the remote command in a local shell.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from scitex_dev._core.config import DevConfig, HostConfig, PackageConfig
from scitex_dev._sync._local import _sync_one_package
from scitex_dev._sync._remote import pull_local

OTHER = "KEEP: other session"
OTHER_EDIT = "x = 'half-done work of another session'\n"
MY_EDIT = "x = 'my edit'\n"
SSH = """#!/usr/bin/env bash
exec sh -c "${@: -1}"
"""


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


class Box:
    """A checkout with an origin, and the two ways to sync it."""

    def __init__(self, base: Path):
        self.base = base
        self.origin = base / "origin.git"
        self.repo = base / "pkg"
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "develop", str(self.origin)],
            check=True,
        )
        subprocess.run(
            ["git", "clone", "-q", str(self.origin), str(self.repo)],
            check=True,
            capture_output=True,
        )
        _git(self.repo, "checkout", "-qb", "develop")
        (self.repo / "a.py").write_text("x = 1\n")
        (self.repo / "b.py").write_text("y = 1\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "first")
        _git(self.repo, "push", "-qu", "origin", "develop")

    def stash_of_another_session(self) -> None:
        self.edit(OTHER_EDIT)
        _git(self.repo, "stash", "push", "-m", OTHER)

    def another_session_stashes_during_the_pull(self) -> None:
        self.edit(OTHER_EDIT)
        commit = _git(self.repo, "stash", "create")
        _git(self.repo, "checkout", "--", "a.py")
        hook = self.repo / ".git" / "hooks" / "post-merge"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ngit stash store -m '{OTHER}' {commit}\n")
        hook.chmod(0o755)

    def edit(self, text: str) -> None:
        (self.repo / "a.py").write_text(text)

    def push_from_elsewhere(self, name: str) -> None:
        clone = self.base / "elsewhere"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(clone)], check=True)
        (clone / name).write_text("x = 'upstream'\n")
        _git(clone, "commit", "-qam", "upstream")
        _git(clone, "push", "-q")

    def break_origin(self) -> None:
        _git(self.repo, "remote", "set-url", "origin", str(self.base / "gone.git"))

    def subjects(self) -> list[str]:
        return _git(self.repo, "stash", "list", "--format=%gs").splitlines()

    def sync(self, way: str) -> dict:
        if way == "here":
            package = PackageConfig("pkg", str(self.repo), "pkg")
            config = DevConfig(packages=[package], hosts=[])
            return pull_local(confirm=True, config=config)["pkg"]
        host = HostConfig(
            name="far",
            hostname="far.example.com",
            user="someone",
            role="dev",
            remote_base=str(self.base),
            pip_bin="false",
        )
        install = way == "far, install fails"
        return _sync_one_package(host, "pkg", True, install)


@pytest.fixture
def box(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "ssh").write_text(SSH)
    (tools / "ssh").chmod(0o755)
    wanted = {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "a",
        "GIT_AUTHOR_EMAIL": "a@example.com",
        "GIT_COMMITTER_NAME": "a",
        "GIT_COMMITTER_EMAIL": "a@example.com",
    }
    before = {name: os.environ.get(name) for name in wanted}
    os.environ.update(wanted)
    try:
        yield Box(tmp_path)
    finally:
        for name, value in before.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


both_ways = pytest.mark.parametrize("way", ["here", "far"])


@both_ways
def test_clean_checkout_leaves_the_stash_of_another_session(box, way):
    # Arrange
    box.stash_of_another_session()
    (box.repo / "notes.txt").write_text("untracked\n")
    # Act
    box.sync(way)
    # Assert
    assert box.subjects() == [f"On develop: {OTHER}"]


@both_ways
def test_clean_checkout_stays_clean(box, way):
    # Arrange
    box.stash_of_another_session()
    (box.repo / "notes.txt").write_text("untracked\n")
    # Act
    box.sync(way)
    # Assert
    assert (box.repo / "a.py").read_text() == "x = 1\n"


@both_ways
def test_own_edits_come_back_and_the_other_entry_stays(box, way):
    # Arrange
    box.another_session_stashes_during_the_pull()
    box.edit(MY_EDIT)
    box.push_from_elsewhere("b.py")
    # Act
    result = box.sync(way)
    # Assert
    assert (
        result["status"],
        (box.repo / "a.py").read_text(),
        (box.repo / "b.py").read_text(),
        box.subjects(),
    ) == ("ok", MY_EDIT, "x = 'upstream'\n", [OTHER])


def test_conflict_on_a_host_is_an_error(box):
    # Arrange
    box.edit(MY_EDIT)
    box.push_from_elsewhere("a.py")
    # Act
    result = box.sync("far")
    # Assert
    assert result["status"] == "error"


@both_ways
def test_conflict_names_the_entry_that_holds_the_edits(box, way):
    # Arrange
    box.edit(MY_EDIT)
    box.push_from_elsewhere("a.py")
    # Act
    result = box.sync(way)
    # Assert
    kept = _git(box.repo, "stash", "list", "--format=%H")
    assert f"git stash apply {kept}" in result["error"]


def test_failed_pull_on_a_host_puts_the_edits_back(box):
    # Arrange
    box.edit(MY_EDIT)
    box.break_origin()
    # Act
    box.sync("far")
    # Assert
    assert (box.repo / "a.py").read_text() == MY_EDIT


@both_ways
def test_failed_pull_is_an_error_that_says_where_the_edits_are(box, way):
    # Arrange
    box.edit(MY_EDIT)
    box.break_origin()
    # Act
    result = box.sync(way)
    # Assert
    assert (result["status"], "edits are back in the checkout" in result["error"]) == (
        "error",
        True,
    )


def test_failed_install_does_not_keep_the_edits_in_the_stash(box):
    # Arrange
    box.edit(MY_EDIT)
    # Act
    result = box.sync("far, install fails")
    # Assert
    assert (result["status"], (box.repo / "a.py").read_text()) == ("error", MY_EDIT)


def test_untracked_file_alone_is_not_called_stashed(box):
    # Arrange
    (box.repo / "notes.txt").write_text("untracked\n")
    # Act
    result = box.sync("here")
    # Assert
    assert result["stashed"] is False


# EOF
