"""The shipped lint hook, run for real with this checkout's linter."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from scitex_dev._hooks import run_lint_sh_path


@pytest.fixture
def lint_hook(tmp_path):
    """Run the hook on a Python file that holds ``source``."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    command = bin_dir / "scitex-dev"
    command.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m scitex_dev "$@"\n')
    command.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}

    def run(source: str) -> subprocess.CompletedProcess:
        edited = tmp_path / "src" / "edited.py"  # a library file, not a script
        edited.parent.mkdir()
        edited.write_text(source)
        return subprocess.run(
            ["bash", run_lint_sh_path()],
            input=json.dumps({"tool_input": {"file_path": str(edited)}}),
            capture_output=True,
            text=True,
            env=env,
            cwd=tmp_path,
            timeout=120,
        )

    return run


def test_an_edit_that_leaves_a_clean_file_passes(lint_hook):
    # Arrange
    source = "def double(x):\n    return 2 * x\n"
    # Act
    result = lint_hook(source)
    # Assert
    assert result.returncode == 0, result.stderr


def test_an_edit_that_leaves_an_error_is_blocked_with_its_rule(lint_hook):
    # Arrange
    source = "def double(x:\n"
    # Act
    result = lint_hook(source)
    # Assert
    assert (result.returncode, "STX-U001" in result.stderr) == (2, True)
