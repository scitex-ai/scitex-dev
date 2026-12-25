#!/usr/bin/env python3
"""``sync_to_hpc`` loses no file of the host.

Real rsync, two made-up folders. ``ssh`` is a small stand-in program that runs
the remote command in a local shell whose home is the made-up host.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from scitex_dev.test_runner import TestConfig as RunnerConfig
from scitex_dev.test_runner import sync_to_hpc

pytestmark = pytest.mark.skipif(
    shutil.which("rsync") is None, reason="rsync is not installed"
)

SSH = """#!/usr/bin/env bash
while [ "$1" != far ]; do shift; done
shift
cd "$FAR_HOME" && HOME="$FAR_HOME" exec sh -c "$*"
"""


@pytest.fixture
def synced(tmp_path):
    """A project was synced onto a checkout that people work in."""
    tools, home, near = tmp_path / "bin", tmp_path / "far", tmp_path / "pkg"
    far = home / "proj" / "pkg"
    for folder in (tools, near, far / ".worktrees" / "topic", far / "results"):
        folder.mkdir(parents=True)
    (tools / "ssh").write_text(SSH)
    (tools / "ssh").chmod(0o755)
    subprocess.run(["git", "init", "-q", str(near)], check=True)
    (near / "new.py").write_text("new\n")
    (near / "both.py").write_text("from here\n")
    (far / "both.py").write_text("edited on the host\n")
    (far / ".env").write_text("K=1\n")
    (far / "results" / "r.csv").write_text("1,2\n")
    (far / ".worktrees" / "topic" / "x.py").write_text("unsaved\n")

    wanted = {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "FAR_HOME": str(home),
        "RSYNC_RSH": "ssh",
    }
    before, folder = {name: os.environ.get(name) for name in wanted}, os.getcwd()
    os.environ.update(wanted)
    os.chdir(near)
    try:
        config = RunnerConfig(hpc_host="far", remote_base="~/proj")
        yield SimpleNamespace(done=sync_to_hpc(config), far=far)
    finally:
        os.chdir(folder)
        for name, value in before.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


@pytest.mark.parametrize(
    "name,text",
    [
        (".env", "K=1\n"),
        ("results/r.csv", "1,2\n"),
        (".worktrees/topic/x.py", "unsaved\n"),
    ],
)
def test_file_that_exists_only_on_the_host_stays(synced, name, text):
    # Arrange
    path = synced.far / name
    # Act
    found = path.read_text() if path.exists() else None
    # Assert
    assert found == text


def test_replaced_file_of_the_host_is_kept(synced):
    # Arrange
    kept = synced.far / ".pytest-hpc-output" / "replaced"
    # Act
    old = [path.read_text() for path in kept.glob("*/both.py")]
    now = (synced.far / "both.py").read_text()
    # Assert
    assert (old, now) == (["edited on the host\n"], "from here\n")


# EOF
