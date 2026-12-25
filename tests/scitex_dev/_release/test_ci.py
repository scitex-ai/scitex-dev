"""Reading CI runs through a program ``gh`` in a temporary folder.

The real GitHub is never asked.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from scitex_dev._release import ci

CONFIG = SimpleNamespace(
    packages=[SimpleNamespace(name="pkg-a", github_repo="example/pkg-a")]
)
OLD, NEW = "a" * 40, "b" * 40
LOGGED_OUT = "echo 'not logged in' >&2; exit 4\n"


def _run_of(tag, commit, status="completed", conclusion="success"):
    return dict(
        databaseId=1,
        name="publish",
        status=status,
        conclusion=conclusion,
        headBranch=tag,
        headSha=commit,
        url="u",
    )


@contextmanager
def _gh(folder, script):
    """``gh`` is ``script`` for the length of the block."""
    gh = folder / "gh"
    gh.write_text("#!/bin/bash\n" + script)
    gh.chmod(0o755)
    saved = os.environ["PATH"]
    os.environ["PATH"] = f"{folder}{os.pathsep}{saved}"
    try:
        yield
    finally:
        os.environ["PATH"] = saved


def _answers(folder, *lists):
    """Script: the first list for the first question, the last one for ever."""
    for i, runs in enumerate(lists, 1):
        (folder / f"answer-{i}").write_text(json.dumps(runs))
    return (
        f'n=$(( $(cat "{folder}/asked" 2>/dev/null || echo 0) + 1 ))\n'
        f'[ "$n" -gt {len(lists)} ] && n={len(lists)}\n'
        f'echo "$n" > "{folder}/asked"\n'
        f'cat "{folder}/answer-$n"\n'
    )


def _wait(**kwargs):
    kwargs = {"timeout": 1, "poll_interval": 0.2, **kwargs}
    return ci.wait_for_workflow("example/pkg-a", **kwargs)


def test_the_run_of_the_last_release_is_not_the_answer(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v1.0.0", OLD)])
    # Act
    with _gh(tmp_path, script):
        run = _wait(tag="v1.0.1")
    # Assert
    assert run is None


def test_the_run_of_the_asked_tag_is_found_when_it_appears(tmp_path):
    # Arrange
    old, new = _run_of("v1.0.0", OLD), _run_of("v1.0.1", NEW)
    script = _answers(tmp_path, [old], [new, old])
    # Act
    with _gh(tmp_path, script):
        run = _wait(tag="v1.0.1", timeout=20)
    # Assert
    assert run.branch == "v1.0.1"


def test_the_run_of_the_asked_commit_is_found(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v2", OLD), _run_of("v1", NEW)])
    # Act
    with _gh(tmp_path, script):
        run = _wait(commit=NEW, timeout=20)
    # Assert
    assert run.commit == NEW


def test_a_moved_tag_needs_the_asked_commit_too(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v1.0.1", OLD)])
    # Act
    with _gh(tmp_path, script):
        run = _wait(tag="v1.0.1", commit=NEW)
    # Assert
    assert run is None


def test_a_run_that_waits_for_approval_is_not_complete(tmp_path):
    # Arrange
    waiting = _run_of("v1.0.1", NEW, status="waiting", conclusion=None)
    script = _answers(tmp_path, [waiting])
    # Act
    with _gh(tmp_path, script):
        run = _wait(tag="v1.0.1")
    # Assert
    assert run is None


def test_waiting_for_nothing_in_particular_is_refused(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v1.0.0", OLD)])
    # Act
    # Assert
    with _gh(tmp_path, script), pytest.raises(ValueError, match="the tag or the commit"):
        _wait()


def test_a_wait_that_never_got_an_answer_is_an_error(tmp_path):
    # Arrange
    script = LOGGED_OUT
    # Act
    # Assert
    with _gh(tmp_path, script), pytest.raises(RuntimeError, match="not logged in"):
        _wait(tag="v1.0.1")


def test_wait_all_refuses_a_package_without_a_tag(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v1.0.0", OLD)])
    # Act
    # Assert
    with _gh(tmp_path, script), pytest.raises(ValueError, match="pkg-a"):
        ci.wait_all_pypi(config=CONFIG, timeout=1, poll_interval=1)


def test_wait_all_waits_for_the_tag_of_the_package(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("v1.0.0", OLD)])
    tags = {"pkg-a": "v1.0.1"}
    # Act
    with _gh(tmp_path, script):
        runs = ci.wait_all_pypi(config=CONFIG, timeout=1, poll_interval=1, tags=tags)
    # Assert
    assert runs == {"pkg-a": None}


def test_check_ci_names_the_error_of_gh(tmp_path):
    # Arrange
    script = LOGGED_OUT
    # Act
    with _gh(tmp_path, script):
        status = ci.check_ci(config=CONFIG)["pkg-a"]
    # Assert
    assert status.error == "not logged in"


def test_check_ci_names_an_error_without_words(tmp_path):
    # Arrange
    script = "exit 4\n"
    # Act
    with _gh(tmp_path, script):
        status = ci.check_ci(config=CONFIG)["pkg-a"]
    # Assert
    assert status.error == "gh failed with exit code 4"


def test_an_unread_package_is_never_nothing_failing(tmp_path):
    # Arrange
    script = LOGGED_OUT
    # Act
    # Assert
    with _gh(tmp_path, script), pytest.raises(RuntimeError, match="pkg-a: not logged in"):
        ci.get_failing_packages(config=CONFIG)


def test_a_failing_package_is_named(tmp_path):
    # Arrange
    script = _answers(tmp_path, [_run_of("develop", NEW, conclusion="failure")])
    # Act
    with _gh(tmp_path, script):
        failing = ci.get_failing_packages(config=CONFIG)
    # Assert
    assert failing == ["pkg-a"]
