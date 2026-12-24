"""The command `ecosystem validate-skills-drift`: what stops it before any work."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

COMMAND = [sys.executable, "-m", "scitex_dev", "ecosystem", "validate-skills-drift"]


@pytest.fixture
def call(tmp_path):
    """Start the real command; its results stay in the temporary folder."""

    def call(*words):
        return subprocess.run(
            [*COMMAND, *words, "--no-cards", "--results", str(tmp_path / "results")],
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "SCITEX_DEV_CURRENCY_SEVERITY": "silent"},
        )

    return call


def test_without_a_working_sac_the_exit_code_is_3(call, tmp_path):
    # Arrange
    missing = str(tmp_path / "no-sac")
    # Act
    done = call("scitex-io", "--reader", missing)
    # Assert
    assert done.returncode == 3


def test_without_a_working_sac_the_reason_is_in_the_json(call, tmp_path):
    # Arrange
    missing = str(tmp_path / "no-sac")
    # Act
    done = call("scitex-io", "--reader", missing, "--json")
    # Assert
    assert "no sealed reader" in json.loads(done.stdout)["reason"]


def test_without_a_working_sac_nothing_is_written(call, tmp_path):
    # Arrange
    missing = str(tmp_path / "no-sac")
    # Act
    call("scitex-io", "--reader", missing)
    # Assert
    assert not (tmp_path / "results").exists()


def test_an_unknown_package_is_wrong_use(call):
    # Arrange
    name = "no-such-package"
    # Act
    done = call(name, "--dry-run")
    # Assert
    assert done.returncode == 2
