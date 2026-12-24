"""§6 and public names that are ``None`` because an extra is missing.

A real package is written to `tmp_path`. It imports an optional module that
is not installed, and binds its four functions to ``None``. A subprocess with
that directory as cwd runs the real check.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

_INIT = """
try:
    from ._hdf5 import h5_copy, h5_list, h5_repack, h5_verify
except ImportError:
    h5_copy = h5_list = h5_repack = h5_verify = None
from . import table


def load():
    return None


def __getattr__(name):
    if name == "h5_serve":
        import scitex_extra_that_is_not_installed
    raise AttributeError(name)


__all__ = [
    "h5_copy", "h5_list", "h5_repack", "h5_verify", "h5_serve", "load", "table", "gone"
]
"""
_HDF5 = """
import scitex_extra_that_is_not_installed


def h5_copy(): ...
def h5_list(): ...
def h5_repack(): ...
def h5_verify(): ...
"""
_TABLE = """
merge = None
__all__ = ["merge"]
"""
_PROBE = """
import json, sys
from pathlib import Path
from scitex_dev._cli.audit._summary._mcp_parity import _check_api_parity
out = []
_check_api_parity("scitex-extra-fixture", set(json.loads(sys.argv[1])), out, repo=Path.cwd())
print(json.dumps([v.message for v in out]))
"""
_H5_TOOLS = ["h5_copy", "h5_list", "h5_repack", "h5_verify"]
_UNKNOWN_TOOLS = ["cook_rice", "paint_wall", "wash_car", "walk_dog"]


@pytest.fixture
def check(tmp_path):
    """Run §6 for the fixture package; return (findings, stderr)."""
    root = tmp_path / "scitex_extra_fixture"
    root.mkdir()
    (root / "__init__.py").write_text(_INIT)
    (root / "_hdf5.py").write_text(_HDF5)
    (root / "table.py").write_text(_TABLE)

    def _check(tools: list[str]) -> tuple[list[str], str]:
        done = subprocess.run(
            [sys.executable, "-c", _PROBE, json.dumps(["load", *tools])],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        return json.loads(done.stdout.splitlines()[-1]), done.stderr

    return _check


def test_a_name_that_is_none_is_no_finding(check):
    # Arrange
    tools = _H5_TOOLS
    # Act
    findings, _ = check(tools)
    # Assert
    assert findings == []


def test_the_note_names_what_was_not_checked(check):
    # Arrange
    tools = [*_H5_TOOLS, "table_merge"]
    # Act
    _, notes = check(tools)
    # Assert
    assert "could not check 5 MCP tool(s)" in notes and "table_merge" in notes


def test_a_name_that_does_not_exist_is_still_found(check):
    # Arrange
    tools = [*_H5_TOOLS, *_UNKNOWN_TOOLS]
    # Act
    findings, _ = check(tools)
    # Assert
    assert [f.split(" (")[0] for f in findings] == [
        "4 MCP tools have no matching Python API"
    ]


def test_there_is_no_note_when_no_tool_needs_the_missing_name(check):
    # Arrange
    tools: list[str] = []
    # Act
    _, notes = check(tools)
    # Assert
    assert "[unchecked]" not in notes


def test_a_recorded_gap_is_not_stale_when_its_name_is_none(check, tmp_path):
    # Arrange
    from scitex_dev._cli.audit._summary._mcp_parity_baseline import (
        write_parity_baseline,
    )

    write_parity_baseline(tmp_path, {"h5_copy"})
    # Act
    findings, _ = check([])
    # Assert
    assert findings == []


def test_a_name_that_fails_to_load_is_not_checked_either(check):
    # Arrange
    tools = ["h5_serve"]
    # Act
    _, notes = check(tools)
    # Assert
    assert "could not check 1 MCP tool(s)" in notes


def test_a_name_only_listed_in_all_is_not_excused(check):
    # Arrange
    tools = ["gone", *_UNKNOWN_TOOLS]
    # Act
    findings, _ = check(tools)
    # Assert
    assert [f.split(" (")[0] for f in findings] == [
        "5 MCP tools have no matching Python API"
    ]


# EOF
