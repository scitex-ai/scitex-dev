"""Test files that no release contains yet travel with the program."""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

import scitex_dev._release_tester as release_tester

FOLDER = Path(release_tester.__file__).parent
CHAIN = "tests/e2e/test_data_to_reader_journey.py"


def test_the_plan_runs_the_chain_from_data_to_reader():
    # Arrange
    plan = yaml.safe_load((FOLDER / "seams.yaml").read_text())
    # Act
    tests = [t for seam in plan["seams"] for t in seam["tests"]]
    # Assert
    assert CHAIN in tests


def test_the_chain_is_carried_and_not_ignored_by_git():
    # Arrange -- the .gitignore of this repository hides every folder named scitex/
    file = FOLDER / f"unreleased/scitex-python/{CHAIN}.txt"
    check = ["git", "-C", str(FOLDER), "check-ignore", "-q", str(file)]
    # Act
    ignored = subprocess.run(check, check=False).returncode == 0
    # Assert
    assert file.is_file() and not ignored
