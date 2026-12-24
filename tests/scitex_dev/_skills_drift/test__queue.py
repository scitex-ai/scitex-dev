"""Which packages come next."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from scitex_dev._skills_drift._queue import State, choose, read_guide
from scitex_dev._skills_drift._releases import Release

GUIDE = """
| Date | Package | Findings |
|---|---|---|
| 24 Dec 2026 | scitex-writer | 1 |
| 25 Dec 2026 | scitex-writer | 47 |
| 25 Dec 2026 | figrecipe | 55 |
"""


def _release(package, version="1.0", day=1):
    uploaded = datetime(2026, 12, day, tzinfo=timezone.utc)
    return Release(package, package.replace("-", "_"), version, uploaded)


def _names(releases):
    return [r.package for r in releases]


@pytest.fixture
def state(tmp_path):
    return State(tmp_path)


def test_a_version_that_was_inspected_never_comes_again(state):
    # Arrange
    state.update("a", inspected="1.0")
    # Act
    chosen = choose([_release("a")], state)
    # Assert
    assert chosen == []


def test_a_new_release_of_an_inspected_package_comes_first(state):
    # Arrange
    state.update("b", inspected="0.9")
    # Act
    chosen = choose([_release("a", day=1), _release("b", day=9)], state)
    # Assert
    assert _names(chosen) == ["b", "a"]


def test_the_second_place_goes_to_the_one_never_inspected_that_waits_longest(state):
    # Arrange
    for name in "abc":
        state.update(name, inspected="0.9")
    never = [_release("new", day=8), _release("ancient", day=2)]
    # Act
    chosen = choose([_release(n, day=3) for n in "abc"] + never, state)
    # Assert
    assert _names(chosen) == ["a", "ancient", "b", "c", "new"]


def test_a_package_that_could_not_be_finished_goes_behind_the_others(state):
    # Arrange
    state.update("a", tried="2026-12-20T00:00:00Z")
    # Act
    chosen = choose([_release("a", day=1), _release("b", day=5)], state)
    # Assert
    assert _names(chosen) == ["b", "a"]


def test_the_guide_gives_the_last_date_of_each_package():
    # Arrange
    expected = {"scitex-writer": date(2026, 12, 25), "figrecipe": date(2026, 12, 25)}
    # Act
    dates = read_guide(GUIDE)
    # Assert
    assert dates == expected


@pytest.mark.parametrize("day, chosen", [(24, []), (26, ["figrecipe"])])
def test_a_package_of_the_guide_comes_again_after_its_next_release(state, day, chosen):
    # Arrange
    release = _release("figrecipe", day=day)
    # Act
    found = choose([release], state, read_guide(GUIDE))
    # Assert
    assert _names(found) == chosen


def test_the_state_survives_a_new_start(tmp_path):
    # Arrange
    State(tmp_path).update("a", inspected="1.0")
    # Act
    record = State(tmp_path).get("a")
    # Assert
    assert record == {"inspected": "1.0"}
