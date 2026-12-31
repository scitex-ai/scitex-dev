"""Smoke tests for scitex_dev.dev_mcp.handlers — exercise async handlers with mocks.

handlers.py imports `wrap_as_mcp` from `scitex_dev._mcp` (the post-0.11
collapsed package). If the import fails for any reason (e.g. partial
install) we skip rather than fail collection.
"""

from __future__ import annotations

import asyncio
import json
import subprocess

import pytest

dev_mcp = pytest.importorskip("scitex_dev.dev_mcp")
handlers = pytest.importorskip("scitex_dev.dev_mcp.handlers")


HANDLER_NAMES = [
    "fix_mismatches_handler",
    "get_config_handler",
    "list_versions_handler",
    "pull_local_handler",
    "remote_commit_handler",
    "remote_diff_handler",
    "rename_handler",
    "skills_get_handler",
    "skills_list_handler",
    "sync_handler",
    "sync_local_handler",
    "test_hpc_poll_handler",
    "test_hpc_result_handler",
    "test_hpc_run_handler",
    "test_run_handler",
]


def test_all_handlers_exposed():
    """Every handler in __all__ is importable and async."""
    # Arrange
    # Act
    # Assert
    for name in HANDLER_NAMES:
        h = getattr(dev_mcp, name)
        assert asyncio.iscoroutinefunction(h), f"{name} not async"


def test_list_versions_handler_runs_payload_success_is_true():
    """list_versions_handler returns valid JSON wrapping an injected list_versions."""
    # Arrange
    # Act
    # Assert
    out = asyncio.run(
        handlers.list_versions_handler(
            _list_versions_fn=lambda packages=None: {"scitex-dev": "0.0.0"},
        )
    )
    payload = json.loads(out)
    assert payload["success"] is True


def test_list_versions_handler_runs_payload_data_scitex_dev_0_0_0():
    """list_versions_handler returns valid JSON wrapping an injected list_versions."""
    # Arrange
    # Act
    # Assert
    out = asyncio.run(
        handlers.list_versions_handler(
            _list_versions_fn=lambda packages=None: {"scitex-dev": "0.0.0"},
        )
    )
    payload = json.loads(out)
    assert payload["data"] == {"scitex-dev": "0.0.0"}


@pytest.fixture
def repo_with_a_clash(tmp_path):
    """A clean repository in which old_app/x would replace new_app/x."""
    for name in ("old_app", "new_app"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.txt").write_text(f"{name[:3]} text\n")
    who = ["-c", "user.name=t", "-c", "user.email=t@t.invalid"]
    for command in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "start"]):
        subprocess.run(["git", "-C", str(tmp_path), *who, *command], check=True)
    return tmp_path


def test_refused_rename_is_no_success(repo_with_a_clash):
    # Arrange
    call = handlers.rename_handler(
        "old_app", "new_app", directory=str(repo_with_a_clash), confirm=True
    )
    # Act
    answer = json.loads(asyncio.run(call))
    # Assert
    assert (answer["success"], "x.txt" in answer["error"]) == (False, True)


def test_rename_says_when_git_cannot_answer(repo_with_a_clash):
    # Arrange
    (repo_with_a_clash / ".git" / "index").write_bytes(b"not an index")
    call = handlers.rename_handler(
        "old_app", "new_app", directory=str(repo_with_a_clash), confirm=True
    )
    # Act
    answer = json.loads(asyncio.run(call))
    # Assert
    assert answer["error"].startswith("Cannot tell whether")
