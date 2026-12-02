"""`scitex-dev ecosystem audit-pypi-publication`: wiring and exit policy."""

import pytest
from click.testing import CliRunner

from scitex_dev._cli.ecosystem._cmds._audit_pypi_publication import (
    EXIT_FAILURE,
    EXIT_FINDINGS,
    select_exit_code,
)


def _help_text():
    from scitex_dev._cli import main

    return (
        CliRunner()
        .invoke(main, ["ecosystem", "audit-pypi-publication", "--help"])
        .output
    )


@pytest.mark.parametrize(
    "flag", ["--json", "--write-cards", "--notify", "--dry-run", "--repo"]
)
def test_command_is_registered_with_its_flags(flag):
    # Arrange
    text = _help_text()
    # Act
    present = flag in text
    # Assert
    assert present


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        ({"errors": [], "findings": []}, 0),
        ({"errors": [], "findings": [{"repo": "x"}]}, EXIT_FINDINGS),
        (
            {"errors": ["delivery: SMTPException"], "findings": [{"repo": "x"}]},
            EXIT_FAILURE,
        ),
    ],
    ids=["clean", "findings", "failure-wins"],
)
def test_exit_code_reflects_findings_and_failures(report, expected):
    # Arrange
    payload = dict(report)
    # Act
    code = select_exit_code(payload)
    # Assert
    assert code == expected


