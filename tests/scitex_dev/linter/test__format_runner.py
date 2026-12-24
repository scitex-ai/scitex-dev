"""``linter format-files --json`` prints one JSON document and nothing else."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("click")

from click.testing import CliRunner

from scitex_dev.linter.cli import main_group

DIRTY = "import numpy as np\n\nx = np.zeros(3)\nnp.save('a.npy', x)\n"


@pytest.fixture
def dirty_file(tmp_path: Path) -> Path:
    path = tmp_path / "script.py"
    path.write_text(DIRTY)
    return path


def _format(path, *flags):
    return CliRunner().invoke(main_group, ["format-files", str(path), *flags])


@pytest.mark.parametrize(
    "flags,written",
    [((), True), (("--check",), False), (("--dry-run",), False)],
)
def test_json_lists_the_changed_file(dirty_file, flags, written):
    # Arrange
    expected = [{"file": str(dirty_file), "changed": True, "written": written}]
    # Act
    result = _format(dirty_file, "--json", *flags)
    # Assert
    assert json.loads(result.stdout)["files"] == expected


def test_json_counts_the_changed_files(dirty_file):
    # Arrange
    expected = 1
    # Act
    result = _format(dirty_file, "--json", "--dry-run")
    # Assert
    assert json.loads(result.stdout)["changed"] == expected


def test_json_carries_the_diff(dirty_file):
    # Arrange
    header = f"--- {dirty_file}\n"
    # Act
    result = _format(dirty_file, "--json", "--dry-run", "--diff")
    # Assert
    assert json.loads(result.stdout)["files"][0]["diff"].startswith(header)


def test_json_covers_a_notebook(tmp_path):
    # Arrange
    cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": DIRTY.splitlines(keepends=True),
    }
    path = tmp_path / "book.ipynb"
    path.write_text(
        json.dumps(
            {"cells": [cell], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
        )
    )
    # Act
    result = _format(path, "--json", "--dry-run")
    # Assert
    assert [row["file"] for row in json.loads(result.stdout)["files"]] == [str(path)]


def test_json_of_a_missing_path_carries_the_error(tmp_path):
    # Arrange
    path = tmp_path / "missing"
    # Act
    result = _format(path, "--json")
    # Assert
    assert json.loads(result.stdout)["error"] == f"{path} not found"


def test_json_of_an_empty_directory_lists_no_file(tmp_path):
    # Arrange
    expected = []
    # Act
    result = _format(tmp_path, "--json")
    # Assert
    assert json.loads(result.stdout)["files"] == expected


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_check_ends_with_code_one_in_both_formats(dirty_file, flags):
    # Arrange
    expected = 1
    # Act
    result = _format(dirty_file, "--check", *flags)
    # Assert
    assert result.exit_code == expected


def test_plain_output_stays_as_it_was(dirty_file):
    # Arrange
    expected = f"Would fix {dirty_file}\n\n1 file(s) would be fixed (dry-run)\n"
    # Act
    result = _format(dirty_file, "--dry-run")
    # Assert
    assert result.stdout == expected


# EOF
