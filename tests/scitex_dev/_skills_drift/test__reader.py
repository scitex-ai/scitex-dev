"""The call of the sealed reader, with a small executable in place of sac."""

from __future__ import annotations

import json

import pytest

from scitex_dev._release_tester._shell import CouldNotRun
from scitex_dev._skills_drift._reader import Reader

FINDING = {"kind": "wrong", "page": "a.md", "why": "w", "correct": "c"}


@pytest.fixture
def inputs(tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    (folder / "package.txt").write_text("tinypkg 1.2.0\n")
    return folder


def test_a_missing_sac_is_said_in_plain_words(tmp_path):
    # Arrange
    reader = Reader(str(tmp_path / "no-sac"))
    # Act
    def act():
        return reader.check()

    # Assert
    with pytest.raises(CouldNotRun, match="name the command with --reader"):
        act()


def test_a_sac_without_the_command_is_refused():
    # Arrange
    reader = Reader("false")
    # Act
    def act():
        return reader.check()

    # Assert
    with pytest.raises(CouldNotRun, match="no sealed reader"):
        act()


def test_a_command_with_variables_in_front_is_accepted(sac):
    # Arrange
    reader = Reader(f"env SOME_NAME=1 {sac()}")
    # Act
    answer = reader.check()
    # Assert
    assert answer is None


def test_the_findings_of_the_reader_come_back(sac, inputs, tmp_path):
    # Arrange
    reader = Reader(sac(json.dumps([FINDING])))
    # Act
    findings, _, _ = reader.read(inputs, tmp_path / "reader")
    # Assert
    assert findings == [FINDING]


@pytest.mark.parametrize("text", ["not json", "{}", '[{"kind": "ugly"}]'])
def test_an_unusable_list_is_no_empty_list(sac, inputs, tmp_path, text):
    # Arrange
    reader = Reader(sac(text))
    # Act
    def act():
        return reader.read(inputs, tmp_path / "reader")

    # Assert
    with pytest.raises(CouldNotRun):
        act()


def test_a_failed_reader_gives_the_reason_of_sac(sac, inputs, tmp_path):
    # Arrange
    reader = Reader(sac(code=96))
    # Act
    def act():
        return reader.read(inputs, tmp_path / "reader")

    # Assert
    with pytest.raises(CouldNotRun, match="the reader ended with exit 96: no account"):
        act()
