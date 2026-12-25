#!/usr/bin/env python3
"""A sync command that did not sync a package does not end with 0.

``ssh`` is a stand-in program that always fails; the checkout is made up.
"""

from __future__ import annotations

import os
import subprocess

import pytest

pytest.importorskip("click")

from click.testing import CliRunner
from scitex_dev._cli import main

CONFIG = """\
packages:
  - name: scitex-io
    local_path: {repo}
hosts:
  - name: far
    hostname: far.example.com
    user: someone
    packages: [scitex-io]
"""
IDENTITY = ("-c", "user.name=a", "-c", "user.email=a@example.com")


@pytest.fixture
def env(tmp_path):
    origin, repo, tools = tmp_path / "o.git", tmp_path / "pkg", tmp_path / "bin"
    tools.mkdir()
    (tools / "ssh").write_text("#!/bin/sh\necho no route >&2\nexit 255\n")
    (tools / "ssh").chmod(0o755)
    commands = (
        ("init", "-q", "--bare", "-b", "develop", str(origin)),
        ("init", "-q", "-b", "develop", str(repo)),
        ("-C", str(repo), *IDENTITY, "commit", "-q", "--allow-empty", "-m", "first"),
        ("-C", str(repo), "remote", "add", "origin", str(origin)),
        ("-C", str(repo), "push", "-q", "origin", "develop"),
    )
    for command in commands:
        subprocess.run(["git", *command], check=True, capture_output=True)
    config = tmp_path / "config.yaml"
    config.write_text(CONFIG.format(repo=repo))
    return {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "SCITEX_DEV_CONFIG": str(config),
        "SCITEX_DEV_KNOB_STATE": str(tmp_path / "knobs.json"),
        "SCITEX_DEV_HOSTS": None,
    }


COMMANDS = [
    ("sync-remote", "-h", "far", "-p", "scitex-io"),
    ("validate-versions", "--apply", "--host", "far", "--package", "scitex-io"),
]


@pytest.mark.parametrize("command", COMMANDS)
def test_failed_package_ends_with_one(env, command):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", *command], env=env)
    # Assert
    assert result.exit_code == 1


@pytest.mark.parametrize("command", COMMANDS)
def test_failed_package_is_named(env, command):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", *command], env=env)
    # Assert
    assert "error: not synced: far/scitex-io" in result.stderr


# EOF
