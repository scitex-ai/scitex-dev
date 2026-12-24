"""What a program finds on the pages of a real small package, and what it leaves alone."""

from __future__ import annotations

import pytest
from scitex_dev._skills_drift._check_pages import command_words, is_empty
from scitex_dev._skills_drift._install import collect


@pytest.fixture(scope="module")
def machine(tiny_python, tmp_path_factory):
    folder = tmp_path_factory.mktemp("checked")
    _, machine = collect(
        tiny_python, "tinypkg", "tinypkg", folder / "input", folder / "home"
    )
    return machine


def _whys(machine, page):
    return [f["why"] for f in machine["findings"] if f["page"] == f"tinypkg/{page}"]


def test_the_two_template_pages_are_found_empty(machine):
    # Arrange
    findings = machine["findings"]
    # Act
    empty = [f["page"] for f in findings if f["kind"] == "empty"]
    # Assert
    assert empty == ["tinypkg/02_quick-start.md", "tinypkg/03_python-api.md"]


@pytest.mark.parametrize("page", ["SKILL.md", "04_right.md", "06_history.md", "07_denial.md"])
def test_a_right_page_has_no_finding(machine, page):
    # Arrange
    expected = []
    # Act
    whys = _whys(machine, page)
    # Assert
    assert whys == expected


@pytest.mark.parametrize(
    "missing",
    [
        "The command `tinypkg shrink` does not exist.",
        "The option --speed of `tinypkg grow` does not exist.",
        "`from tinypkg import mak` fails: there is no such name.",
        "`import tinypkg.nothing` fails: there is no such name.",
    ],
)
def test_a_name_that_does_not_exist_is_found(machine, missing):
    # Arrange
    page = "05_wrong.md"
    # Act
    whys = _whys(machine, page)
    # Assert
    assert missing in whys


def test_a_wrong_page_has_no_other_finding(machine):
    # Arrange
    page = "05_wrong.md"
    # Act
    whys = _whys(machine, page)
    # Assert
    assert len(whys) == 4


def test_a_name_the_page_calls_removed_is_listed_as_not_judged(machine):
    # Arrange
    page = "tinypkg/06_history.md"
    # Act
    listed = [line for line in machine["not_judged"] if line.startswith(page)]
    # Assert
    assert len(listed) == 1


def test_a_finding_proposes_the_name_that_exists(machine):
    # Arrange
    finding = next(f for f in machine["findings"] if "import mak`" in f["why"])
    # Act
    correct = finding["correct"]
    # Assert
    assert correct == "Names that exist: make."


def test_a_page_that_mentions_todo_beside_text_is_not_empty():
    # Arrange
    text = "# Work\n\nThe list of open work.\n\nTODO: more.\n"
    # Act
    empty = is_empty(text, "tinypkg")
    # Assert
    assert not empty


@pytest.mark.parametrize(
    "text, words",
    [
        ("$ A=1 tiny grow --x 2 # why", ["tiny", "grow", "--x", "2"]),
        ("tiny grow > out.txt", ["tiny", "grow"]),
        ("tiny-other grow", None),
    ],
)
def test_the_words_of_a_call_are_cut_out(text, words):
    # Arrange
    programs = {"tiny"}
    # Act
    found = command_words(text, programs)
    # Assert
    assert found == words


def test_a_program_that_turns_into_another_one_does_not_end_the_check(machine):
    # Arrange
    expected = "the commands of tinypkg-shell: it is no click program"
    # Act
    not_judged = machine["not_judged"]
    # Assert
    assert expected in not_judged
