"""A file no rule could look into is a finding, not a clean file."""

import json

import pytest

from scitex_dev.linter._dispatch import lint_file
from scitex_dev.linter._ipynb import as_python


def _ids(path):
    return [issue.rule.id for issue in lint_file(str(path))]


@pytest.mark.parametrize(
    "content", [b"def f(:\n", b"x = 1\x00\n", "x = 'é'\n".encode("latin-1")]
)
def test_a_file_that_is_not_python_is_reported(tmp_path, content):
    # Arrange
    path = tmp_path / "broken.py"
    path.write_bytes(content)
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-U001"]


def test_the_line_of_the_mistake_is_named(tmp_path):
    # Arrange
    path = tmp_path / "broken.py"
    path.write_text("x = 1\n\ndef f(:\n")
    # Act
    issue = lint_file(str(path))[0]
    # Assert
    assert (issue.line, issue.source_line) == (3, "def f(:")


def test_an_incomplete_example_in_markdown_is_no_finding(tmp_path):
    # Arrange
    path = tmp_path / "notes.md"
    path.write_text("```python\nwith open(p) as f:\n```\n")
    # Act
    ids = _ids(path)
    # Assert
    assert ids == []


def _notebook(tmp_path, *cells):
    path = tmp_path / "book.ipynb"
    path.write_text(
        json.dumps({"cells": [{"cell_type": "code", "source": c} for c in cells]})
    )
    return path


@pytest.mark.parametrize(
    "command",
    ["%matplotlib inline", "!pip install x", "files = !ls", "print?", "%%time"],
)
def test_a_cell_with_a_command_is_still_checked(tmp_path, command):
    # Arrange
    path = _notebook(tmp_path, f"{command}\nimport pickle\n")
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-I003"]


def test_a_cell_in_another_language_is_left_out(tmp_path):
    # Arrange
    path = _notebook(tmp_path, "%%bash\nfor f in *; do echo $f; done\n")
    # Act
    ids = _ids(path)
    # Assert
    assert ids == []


def test_a_broken_cell_is_reported_and_the_next_one_checked(tmp_path):
    # Arrange
    path = _notebook(tmp_path, "def f(:\n", "import pickle\n")
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-U001", "STX-I003"]


def test_a_file_that_is_no_notebook_is_reported(tmp_path):
    # Arrange
    path = tmp_path / "book.ipynb"
    path.write_text("{")
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-U001"]


def test_the_lines_keep_their_numbers():
    # Arrange
    cell = "if x:\n    !ls\ny = %pwd\n"
    # Act
    python = as_python(cell)
    # Assert
    assert python == "if x:\n    pass\ny = None\n"


@pytest.mark.parametrize("notebook", [[], {}, {"cells": "not a list"}])
def test_a_notebook_without_a_cell_list_is_reported(tmp_path, notebook):
    # Arrange
    path = tmp_path / "book.ipynb"
    path.write_text(json.dumps(notebook))
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-U001"]


@pytest.mark.parametrize("cell", [None, {"cell_type": "code", "source": [42]}])
def test_a_malformed_cell_does_not_stop_later_checks(tmp_path, cell):
    # Arrange
    path = tmp_path / "book.ipynb"
    path.write_text(
        json.dumps({"cells": [cell, {"cell_type": "code", "source": "import pickle"}]})
    )
    # Act
    ids = _ids(path)
    # Assert
    assert ids == ["STX-U001", "STX-I003"]
