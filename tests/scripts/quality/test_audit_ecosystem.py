"""Regression tests for the standalone ecosystem audit registry reader."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO / "scripts" / "quality" / "audit_ecosystem.py"


@pytest.fixture
def audit_command(tmp_path):
    registry = tmp_path / "dev" / "src" / "scitex_dev" / "_ecosystem"
    registry.mkdir(parents=True)
    projects = tmp_path / "proj"
    projects.mkdir()
    report = tmp_path / "audit.json"
    command = [
        sys.executable,
        str(_SCRIPT),
        "--scitex-dev-root",
        str(tmp_path / "dev"),
        "--projects-root",
        str(projects),
        "--out",
        str(report),
    ]
    yield registry, command, report


def test_audit_includes_both_split_registry_parts(audit_command):
    # Arrange
    registry, command, report = audit_command
    (registry / "_registry.py").write_text(
        "ECOSYSTEM = {**ECOSYSTEM_PART_1, **ECOSYSTEM_PART_2}\n", encoding="utf-8"
    )
    for index in (1, 2):
        (registry / f"_registry_data_{index}.py").write_text(
            f'ECOSYSTEM_PART_{index} = {{"test-package-{index}": {{"category": "library"}}}}\n',
            encoding="utf-8",
        )

    # Act
    completed = subprocess.run(command, capture_output=True, text=True, check=True)
    names = [item["package"] for item in json.loads(report.read_text())["packages"]]

    # Assert
    assert (completed.returncode, names) == (0, ["test-package-1", "test-package-2"])


@pytest.mark.parametrize("location", ("_registry.py", "_core.py", "../ecosystem.py"))
def test_audit_retains_unsplit_registry(audit_command, location):
    # Arrange
    registry, command, report = audit_command
    (registry / location).write_text(
        'ECOSYSTEM = {\n    "test-library": {\n        "category": "library",\n    },\n}\n',
        encoding="utf-8",
    )

    # Act
    subprocess.run(command, capture_output=True, text=True, check=True)
    names = [item["package"] for item in json.loads(report.read_text())["packages"]]

    # Assert
    assert names == ["test-library"]


def test_audit_fails_with_an_empty_registry(audit_command):
    # Arrange
    registry, command, report = audit_command
    (registry / "_registry.py").write_text("ECOSYSTEM = {}\n", encoding="utf-8")

    # Act
    completed = subprocess.run(command, capture_output=True, text=True)
    status = (completed.returncode, "empty" in completed.stderr, report.exists())

    # Assert
    assert status == (2, True, False)


def test_audit_fails_when_one_split_registry_part_is_missing(audit_command):
    # Arrange
    registry, command, report = audit_command
    (registry / "_registry_data_1.py").write_text(
        'ECOSYSTEM_PART_1 = {"test-library": {"category": "library"}}\n',
        encoding="utf-8",
    )

    # Act
    completed = subprocess.run(command, capture_output=True, text=True)
    status = (
        completed.returncode,
        "_registry_data_2.py" in completed.stderr,
        report.exists(),
    )

    # Assert
    assert status == (2, True, False)


def test_audit_fails_when_selected_categories_have_no_packages(audit_command):
    # Arrange
    registry, command, report = audit_command
    (registry / "_registry.py").write_text(
        'ECOSYSTEM = {\n    "test-dataset": {\n        "category": "dataset",\n    },\n}\n',
        encoding="utf-8",
    )

    # Act
    completed = subprocess.run(command, capture_output=True, text=True)
    status = (
        completed.returncode,
        "no packages found" in completed.stderr,
        report.exists(),
    )

    # Assert
    assert status == (2, True, False)
