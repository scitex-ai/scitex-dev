"""§14 — the `mcp` group has `install`. Real click trees, no mocks."""

from __future__ import annotations

import subprocess
import sys

import click

from scitex_dev._cli.audit._summary._mcp_group import check_mcp_command_group
from scitex_dev._cli.audit._summary._severity import severity_of


def _findings(*names: str, hidden: tuple[str, ...] = (), group: str = "mcp") -> list:
    root = click.Group("demo")
    mcp = click.Group(group)
    root.add_command(mcp)
    for name in names:
        mcp.add_command(click.Command(name, hidden=name in hidden))
    out: list = []
    check_mcp_command_group(root, "demo", out)
    return out


def test_a_group_with_install_is_clean():
    # Arrange
    names = ("start", "install")
    # Act
    found = _findings(*names)
    # Assert
    assert found == []


def test_a_group_without_install_is_a_warning():
    # Arrange
    names = ("start", "doctor")
    # Act
    found = _findings(*names)
    # Assert
    assert [(v.command, v.rule, severity_of(v)) for v in found] == [
        ("demo mcp", "§14", "warn")
    ]


def test_the_retired_name_gets_the_advice_to_rename():
    # Arrange
    names = ("start", "show-installation")
    # Act
    found = _findings(*names)
    # Assert
    assert "rename `show-installation`" in found[0].message


def test_a_hidden_install_does_not_count():
    # Arrange
    names = ("start", "install")
    # Act
    found = _findings(*names, hidden=("install",))
    # Assert
    assert len(found) == 1


def test_a_package_without_an_mcp_group_is_not_asked():
    # Arrange
    names = ("start",)
    # Act
    found = _findings(*names, group="server")
    # Assert
    assert found == []


def test_audit_cli_runs_the_rule(tmp_path):
    # Arrange
    (tmp_path / "mcp_group_fixture.py").write_text(
        "import click\n"
        "main = click.Group('main')\n"
        "main.add_command(click.Group('mcp'))\n"
    )
    info = tmp_path / "mcp_group_fixture-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: mcp-group-fixture\nVersion: 1.0\n"
    )
    (info / "entry_points.txt").write_text(
        "[console_scripts]\nmcp-group-fixture = mcp_group_fixture:main\n"
    )
    # Act
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from scitex_dev._cli.audit._summary._run import _audit_one\n"
            "print([v.rule for v in _audit_one('mcp-group-fixture')[1]])\n",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    # Assert
    assert "'§14'" in result.stdout, result.stderr
