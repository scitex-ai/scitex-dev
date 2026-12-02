"""CLI wiring, exit policy and the scheduled job declaration."""

import subprocess

import pytest
from click.testing import CliRunner

from scitex_dev._cli.ecosystem._cmds._audit_pypi_publication import (
    EXIT_FAILURE,
    EXIT_FINDINGS,
    select_exit_code,
)
from scitex_dev._ecosystem_jobs._placement_provider import provide_placement
from scitex_dev._ecosystem_jobs._provider import JOB_SHELL_BODIES, provide_jobs

JOB = "scitex-dev-pypi-publication-audit"
COMMAND = "scitex-dev ecosystem audit-pypi-publication --write-cards --notify"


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


def _spec():
    return next(j for j in provide_jobs() if j.name == JOB)


def test_job_is_a_daily_timer():
    # Arrange
    spec = _spec()
    # Act
    cadence = (spec.kind, spec.on_unit_active_sec)
    # Assert
    assert cadence == ("timer", "1d")


def test_job_reads_its_host_environment_file():
    # Arrange
    spec = _spec()
    # Act
    env_file = spec.environment_file
    # Assert
    assert env_file == "%h/.scitex/dev/pypi-publication-audit.env"


def test_job_writes_cards_and_mails_for_real():
    # Arrange
    body = JOB_SHELL_BODIES[JOB]
    # Act
    live = COMMAND in body and "--dry-run" not in body
    # Assert
    assert live


@pytest.mark.parametrize(("rc", "unit_ok"), [(0, True), (1, True), (2, False)])
def test_job_treats_findings_as_success_and_failures_as_failure(rc, unit_ok):
    # Arrange
    body = JOB_SHELL_BODIES[JOB].replace(COMMAND, f"(exit {rc})")
    # Act
    returncode = subprocess.run(["bash", "-c", body], capture_output=True, check=False).returncode
    # Assert
    assert (returncode == 0) is unit_ok


def test_job_is_placed_on_exactly_one_host():
    # Arrange
    records = [r for r in provide_placement() if r.job == JOB]
    # Act
    hosts = [h for r in records for h in r.hosts]
    # Assert
    assert len(hosts) == 1
