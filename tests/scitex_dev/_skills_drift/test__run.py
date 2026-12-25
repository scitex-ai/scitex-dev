"""A whole round: a real small package, a small executable as reader, no network."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from scitex_dev._release_tester._shell import CouldNotRun
from scitex_dev._release_tester._slurm import new_run_folder
from scitex_dev._skills_drift._install import collect
from scitex_dev._skills_drift._queue import State
from scitex_dev._skills_drift._reader import Reader
from scitex_dev._skills_drift._releases import Release
from scitex_dev._skills_drift._run import Round

UPLOADED = datetime(2026, 12, 1, tzinfo=timezone.utc)
TINY = Release("tinypkg", "tinypkg", "1.2.0", UPLOADED)
READ = {
    "kind": "wrong",
    "page": "tinypkg/SKILL.md",
    "page_quote": "Grows things.",
    "why": "It shrinks things.",
    "correct": "Shrinks things.",
}


class BrokenBoard:
    def list_by_prefix(self, prefix):
        raise ConnectionError("the board is away")


@pytest.fixture
def results(tmp_path):
    return tmp_path / "results"


@pytest.fixture
def start(tiny_python, results):
    """Run one round on tinypkg with this stand-in for sac."""

    def prepare(release, folder, work):
        return collect(
            tiny_python, release.package, release.module, folder, work / "home"
        )

    def start(command, store=None, prepare=prepare):
        return Round(Reader(command), results, store, prepare).run([TINY], 3)

    return start


def test_findings_give_exit_1(start, sac):
    # Arrange
    command = sac(json.dumps([READ]))
    # Act
    code, _ = start(command)
    # Assert
    assert code == 1


def test_the_list_holds_reader_and_program(start, sac):
    # Arrange
    command = sac(json.dumps([READ]))
    # Act
    _, report = start(command)
    findings = Path(report["packages"][0]["folder"], "findings.json").read_text()
    # Assert
    assert [f["found_by"] for f in json.loads(findings)] == ["reader"] + 6 * ["machine"]


@pytest.mark.parametrize("name", ["findings.json", "notes.md", "report.md"])
def test_the_files_of_a_package_are_written(start, sac, name):
    # Arrange
    command = sac()
    # Act
    _, report = start(command)
    # Assert
    assert Path(report["packages"][0]["folder"], name).is_file()


def test_an_inspected_version_is_remembered(start, sac, results):
    # Arrange
    command = sac()
    # Act
    start(command)
    # Assert
    assert State(results).get("tinypkg")["inspected"] == "1.2.0"


def test_a_round_keeps_an_old_folder_that_it_did_not_make(start, sac, results):
    # Arrange
    folder = results / "20200101T000000Z"
    folder.mkdir(parents=True)
    # Act
    start(sac())
    # Assert
    assert folder.is_dir()


def test_a_round_deletes_an_old_round(start, sac, results):
    # Arrange
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    folder = new_run_folder(results, old, "validate-skills-drift")
    # Act
    start(sac())
    # Assert
    assert not folder.exists()


def test_progress_stays_out_of_the_standard_output(start, sac, capfd):
    # Arrange
    command = sac()
    # Act
    start(command)
    shown = capfd.readouterr()
    # Assert
    assert (shown.out, "tinypkg 1.2.0" in shown.err) == ("", True)


def test_a_reader_that_fails_gives_exit_3(start, sac):
    # Arrange
    command = sac(code=96)
    # Act
    code, _ = start(command)
    # Assert
    assert code == 3


def test_a_version_that_nobody_read_is_not_inspected(start, sac, results):
    # Arrange
    command = sac(code=96)
    # Act
    start(command)
    # Assert
    assert "inspected" not in State(results).get("tinypkg")


def test_a_package_that_cannot_be_installed_gives_exit_3(start, sac):
    # Arrange
    def prepare(release, folder, work):
        raise CouldNotRun("no such version")

    # Act
    code, _ = start(sac(), prepare=prepare)
    # Assert
    assert code == 3


def test_a_package_without_pages_is_no_failure(start, sac):
    # Arrange
    def prepare(release, folder, work):
        return {"pages": 0}, {}

    # Act
    code, _ = start(sac(), prepare=prepare)
    # Assert
    assert code == 0


def test_a_card_that_could_not_be_written_waits_for_the_next_round(start, sac, results):
    # Arrange
    board = BrokenBoard()
    # Act
    start(sac(), store=board)
    # Assert
    assert State(results).get("tinypkg")["card"] == "failed"
