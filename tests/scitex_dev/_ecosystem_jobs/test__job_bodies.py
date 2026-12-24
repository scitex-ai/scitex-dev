"""Shell bodies and log targets of the ecosystem jobs."""

from __future__ import annotations

import os
import subprocess

import pytest

from scitex_dev._ecosystem_jobs._job_bodies import JOB_LOG_TARGETS, JOB_SHELL_BODIES
from scitex_dev._ecosystem_jobs._provider import provide_jobs
from scitex_dev._supervisor._schedule import cadence_sec

SKILLS_SYNC = "scitex-dev-skills-sync"


def test_every_body_belongs_to_a_declared_job():
    # Arrange
    declared = {job.name for job in provide_jobs()}
    # Act
    unknown = set(JOB_SHELL_BODIES) - declared
    # Assert
    assert unknown == set()


def test_every_body_has_its_own_log():
    # Arrange
    bodies = set(JOB_SHELL_BODIES)
    # Act
    without_log = bodies - set(JOB_LOG_TARGETS)
    # Assert
    assert without_log == set()


def test_skills_sync_runs_once_a_day():
    # Arrange
    job = next(j for j in provide_jobs() if j.name == SKILLS_SYNC)
    # Act
    cadence = cadence_sec(job)
    # Assert
    assert cadence == 86400.0


@pytest.mark.parametrize("code", [0, 1])
def test_skills_sync_reports_the_result_of_the_command(tmp_path, code):
    # Arrange -- a program of that name on the PATH that accepts only this call
    program = tmp_path / "scitex-dev"
    program.write_text(f'#!/bin/sh\n[ "$*" = "dev skills sync" ] || exit 9\nexit {code}\n')
    program.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    # Act
    result = subprocess.run(
        ["sh", "-c", JOB_SHELL_BODIES[SKILLS_SYNC]], env=env, check=False
    )
    # Assert
    assert result.returncode == code
