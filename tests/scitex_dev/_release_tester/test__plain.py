"""The seam "plain install", with a small real program."""

from __future__ import annotations

import pytest
from scitex_dev._release_tester._plain import ask_commands

PROGRAM = """#!/bin/bash
case "$*" in
--json) echo '{"data": {"commands": {"good": "", "broken": "", "slow": ""}}}' ;;
"good --help" | list) echo "fine" ;;
"slow --help") exec sleep 30 ;;
"docs --list") echo "scitex-dev package required" >&2; exit 1 ;;
hidden) echo "Traceback (most recent call last):" >&2 ;;
silent) ;;
*) exit 2 ;;
esac
"""


@pytest.fixture
def states(tmp_path):
    program = tmp_path / "program"
    program.write_text(PROGRAM)
    program.chmod(0o755)
    commands = ["list", "docs --list", "hidden", "silent"]
    asked = ask_commands(program, commands, tmp_path, limit=2, jobs=2)
    return {a["command"].removeprefix("program "): a for a in asked}


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("list", "passed"),
        ("docs --list", "failed"),
        ("hidden", "failed"),
        ("silent", "failed"),
        ("good --help", "passed"),
        ("broken --help", "failed"),
        ("slow --help", "failed"),
    ],
)
def test_a_command_passes_only_when_it_works_and_says_something(
    states, command, expected
):
    # Arrange
    asked = states[command]
    # Act
    state = asked["state"]
    # Assert
    assert state == expected


def test_a_failed_command_shows_what_it_said(states):
    # Arrange
    asked = states["docs --list"]
    # Act
    lines = asked["lines"]
    # Assert
    assert lines == ["exit 1", "scitex-dev package required"]
