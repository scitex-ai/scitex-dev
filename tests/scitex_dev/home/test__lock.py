#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Several processes manage one ``~/.scitex`` (real processes, real git).

Regression, 2026-12-22: two agents started together, and one start failed on
the git commit in ``~/.scitex``.
"""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from scitex_dev.home._lock import managed_home_lock

_MANAGE = """
import sys
from pathlib import Path
from scitex_dev.home import ensure_dotscitex_managed_by_git
home, name = Path(sys.argv[1]), sys.argv[2]
spec = home / ".scitex" / "agent-container" / "agents" / name / "spec.yaml"
spec.parent.mkdir(parents=True, exist_ok=True)
print("ready", flush=True)
sys.stdin.readline()
for turn in range(5):
    spec.write_text(f"name: {name}{turn}")
    ensure_dotscitex_managed_by_git(
        home, track=("agent-container/agents/*/spec.yaml",)
    )
"""


@pytest.fixture
def manage(tmp_path):
    """Start a process that manages ``tmp_path`` once it is told to go."""
    started = []

    def _start(name: str) -> subprocess.Popen:
        proc = subprocess.Popen(
            [sys.executable, "-c", _MANAGE, str(tmp_path), name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        started.append(proc)
        proc.stdout.readline()
        return proc

    yield _start
    for proc in started:
        proc.kill()
        proc.communicate()


def test_processes_managing_one_home_together_all_succeed(manage):
    # Arrange
    procs = [manage(f"agent{i}") for i in range(4)]
    # Act
    for proc in procs:
        proc.stdin.write("go\n")
        proc.stdin.flush()
    errors = [proc.communicate(timeout=240)[1] for proc in procs]
    # Assert
    assert [proc.returncode for proc in procs] == [0] * 4, errors


def test_a_call_waits_while_another_process_holds_the_lock(manage, tmp_path):
    # Arrange
    root = tmp_path / ".scitex"
    proc = manage("agent")
    # Act
    with managed_home_lock(root):
        proc.stdin.write("go\n")
        proc.stdin.flush()
        time.sleep(2)
        while_locked = (proc.poll(), (root / ".git").exists())
    # Assert
    assert while_locked == (None, False)
