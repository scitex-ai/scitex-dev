"""One list from two sources, and the short page."""

from __future__ import annotations

import pytest
from scitex_dev._skills_drift._report import merge, title, write_page


def _finding(kind="wrong", quote="uses `x`", **more):
    base = {"kind": kind, "page": "a.md", "page_quote": quote}
    return {**base, "why": f"why {quote}", "correct": "y", **more}


@pytest.fixture
def inputs(tmp_path):
    (tmp_path / "skills").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "skills/a.md").write_text("It uses `x`\nand z.\n")
    (tmp_path / "src/m.py").write_text("y = 1\n")
    return tmp_path


def test_a_place_that_both_found_is_listed_once(inputs):
    # Arrange
    machine = [_finding(found_by="machine")]
    # Act
    merged = merge(machine, [_finding()], inputs)
    # Assert
    assert [f["found_by"] for f in merged] == ["reader"]


@pytest.mark.parametrize(
    "file, quote, found",
    [
        ("m.py", "y = 1", True),
        ("m.py", "y = 2", False),
        ("../skills/a.md", "and z.", False),
        ("", "", True),
    ],
)
def test_the_quotes_are_looked_up(inputs, file, quote, found):
    # Arrange
    finding = _finding(code_file=file, code_quote=quote)
    # Act
    merged = merge([], [finding], inputs)
    # Assert
    assert merged[0]["quotes_found"] is found


def test_the_page_shows_only_the_five_worst(inputs):
    # Arrange
    findings = merge([], [_finding(quote=f"q{i}") for i in range(7)], inputs)
    # Act
    page = write_page("tinypkg", "1.2.0", findings, "", [], [])
    # Assert
    assert "why q4" in page and "why q5" not in page


def test_the_page_says_what_was_not_read(inputs):
    # Arrange
    notes = "Not read: b.md"
    # Act
    page = write_page("tinypkg", "1.2.0", [], notes, [], [])
    # Assert
    assert notes in page


def test_the_title_names_package_number_and_version():
    # Arrange
    findings = [_finding(), _finding()]
    # Act
    line = title("tinypkg", "1.2.0", findings)
    # Assert
    assert line == (
        "Skill pages of tinypkg: 2 places differ from the code (version 1.2.0)"
    )
