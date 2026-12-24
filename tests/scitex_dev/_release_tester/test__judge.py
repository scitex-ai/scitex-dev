"""What the release tester counts as passed, failed and not tested."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import scitex_dev._release_tester as release_tester
import yaml
from scitex_dev._release_tester._judge import (
    judge_guard,
    judge_run,
    judge_seam,
    read_junit,
    why_not_tested,
)

PLAN = yaml.safe_load((Path(release_tester.__file__).parent / "seams.yaml").read_text())
TESTS = """
import pytest

def test_good():
    pass

def test_bad():
    assert "scitex_io" == "4290"

@pytest.fixture
def broken():
    raise RuntimeError("no store")

def test_setup(broken):
    pass

@pytest.mark.skip(reason="needs pdflatex on PATH")
def test_tex():
    pass

@pytest.mark.xfail(reason="known")
def test_known():
    assert False

def test_refused():
    raise OSError("HTTP Error 429: Too Many Requests")
"""


@pytest.fixture
def result(tmp_path):
    """The judgement on a results file that a real pytest wrote."""
    folder = tmp_path
    (folder / "test_sample.py").write_text(TESTS)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    command += ["--junitxml=r.xml", "-o", "junit_family=xunit1", "-c", "/dev/null"]
    subprocess.run(
        [*command, "--rootdir=.", "test_sample.py"],
        cwd=folder,
        check=False,
        capture_output=True,
    )
    return read_junit(folder / "r.xml", PLAN, {"scitex_io": "scitex-io"})


def test_every_test_is_counted_once_in_its_own_state(result):
    # Arrange
    expected = {
        "passed": 1,
        "failed": 1,
        "error": 1,
        "not_tested": 2,
        "expected_failure": 1,
    }
    # Act
    counts = result["counts"]
    # Assert
    assert counts == expected


def test_a_failure_names_the_package_in_its_message(result):
    # Arrange
    failure = next(f for f in result["failures"] if f["test"].endswith("test_bad"))
    # Act
    named = failure["packages_named_in_error"]
    # Assert
    assert named == ["scitex-io"]


@pytest.mark.parametrize(
    "test, kind",
    [
        ("test_tex", "missing program"),
        ("test_refused", "service refused"),
        ("test_known", "expected failure (marked by the package)"),
    ],
)
def test_an_untested_test_is_listed_with_its_kind(result, test, kind):
    # Arrange
    kinds = {u["test"].rpartition("::")[2]: u["kind"] for u in result["not_tested"]}
    # Act
    found = kinds[test]
    # Assert
    assert found == kind


def test_a_missing_results_file_counts_nothing(tmp_path):
    # Arrange
    missing = tmp_path / "none.xml"
    # Act
    counts = read_junit(missing, PLAN, {})["counts"]
    # Assert
    assert sum(counts.values()) == 0


@pytest.mark.parametrize(
    "numbers, exit_code, has_results, options, state",
    [
        ({"passed": 3}, 0, True, {}, "passed"),
        ({"passed": 3, "failed": 1}, 1, True, {}, "failed"),
        ({"error": 1}, 1, True, {}, "failed"),
        ({"not_tested": 4}, 0, True, {}, "not tested"),
        ({}, 5, True, {}, "not tested"),
        ({}, 4, False, {}, "could not run"),
        ({"passed": 3}, 0, True, {"timed_out": True}, "failed"),
        ({"passed": 3}, 0, True, {"foreign_imports": True}, "could not run"),
    ],
)
def test_state_of_a_seam(numbers, exit_code, has_results, options, state):
    # Arrange
    counts = {"passed": 0, "failed": 0, "error": 0, "not_tested": 0, **numbers}
    # Act
    judged = judge_seam(counts, exit_code, has_results, **options)
    # Assert
    assert judged == state


@pytest.mark.parametrize(
    "states, expected",
    [
        (["passed", "passed"], (0, "passed")),
        (["passed", "not tested"], (0, "passed, with parts not tested")),
        (["passed", "failed", "could not run"], (1, "failed")),
        (["passed", "could not run"], (3, "could not run")),
        ([], (3, "could not run")),
    ],
)
def test_verdict_of_a_run(states, expected):
    # Arrange
    seams = [{"state": state} for state in states]
    # Act
    judged = judge_run(seams)
    # Assert
    assert judged == expected


def test_a_passed_seam_with_untested_tests_is_named_in_the_verdict():
    # Arrange
    seams = [{"state": "passed", "not_tested": [{"test": "x"}]}]
    # Act
    _, verdict = judge_run(seams)
    # Assert
    assert verdict == "passed, with parts not tested"


@pytest.mark.parametrize(
    "bad, harmless, state",
    [(2, 0, "passed"), (0, 0, "failed"), (1, 0, "failed"), (2, 2, "failed")],
)
def test_a_guard_stops_the_bad_call_only(bad, harmless, state):
    # Arrange
    exits = (bad, harmless)
    # Act
    judged, _ = judge_guard(*exits)
    # Assert
    assert judged == state


def test_an_untested_seam_gives_each_reason_once():
    # Arrange
    untested = [{"reason": r} for r in ("needs TeX", "needs TeX", "needs yq")]
    # Act
    reason = why_not_tested(untested)
    # Assert
    assert reason == "needs TeX; needs yq"
