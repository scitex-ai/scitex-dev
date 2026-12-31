"""Regression tests: ``rename-symbols`` must not skip text files silently.

Observed 2026-12-03 on a dotfiles tree: YAML specs and Markdown under hidden
directories (``.scitex/``, ``.agents/``), a systemd ``.service`` unit and a
launchd ``.plist`` were left untouched while the summary reported success.
Every test here builds a real tree under ``tmp_path``.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from scitex_dev.rename import execute_rename, preview_rename

OLD = "~/.scitex/orochi/shared/skills/"
NEW = "~/.scitex/skills/"
LINE = f"claude --add-dir {OLD}\n"


def _execute(directory: Path, pattern: str, replacement: str, **kwargs):
    return execute_rename(
        pattern,
        replacement,
        directory=str(directory),
        uncommitted_check_fn=lambda _dir: False,
        safety_check_fn=lambda _dir: None,
        **kwargs,
    )


@pytest.fixture
def dotfiles_tree(tmp_path: Path) -> dict[str, Path]:
    files = {
        "hidden_yaml": tmp_path / "src/.scitex/orochi/shared/agents/head/spec.yaml",
        "hidden_md": tmp_path / "src/.scitex/agent-container/.agents/AGENTS.md",
        "systemd": tmp_path / "schedule/scitex-email-triage.service",
        "launchd": tmp_path / "deployment/launchd/ai.scitex.agent.plist",
        "no_suffix": tmp_path / "bin/run-agent",
    }
    for path in files.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(LINE)
    return files


@pytest.mark.parametrize(
    "key", ["hidden_yaml", "hidden_md", "systemd", "launchd", "no_suffix"]
)
def test_literal_rename_reaches_every_text_file(dotfiles_tree, key):
    # Arrange
    root = dotfiles_tree["systemd"].parents[1]
    # Act
    _execute(root, OLD, NEW)
    # Assert
    assert dotfiles_tree[key].read_text() == f"claude --add-dir {NEW}\n"


@pytest.mark.parametrize(
    "key", ["hidden_yaml", "hidden_md", "systemd", "launchd", "no_suffix"]
)
def test_regex_rename_reaches_every_text_file(dotfiles_tree, key):
    # Arrange
    root = dotfiles_tree["systemd"].parents[1]
    # Act
    _execute(root, r"~/\.scitex/orochi/shared/skills/", NEW, regex=True)
    # Assert
    assert dotfiles_tree[key].read_text() == f"claude --add-dir {NEW}\n"


def _swap_env(name: str, value: str | None):
    saved = os.environ.get(name)
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value
    yield
    if saved is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = saved


@pytest.fixture
def no_rg_config():
    """Run as a shell without RIPGREP_CONFIG_PATH (rg then hides dot-dirs)."""
    yield from _swap_env("RIPGREP_CONFIG_PATH", None)


@pytest.fixture
def hostile_rg_config(tmp_path_factory):
    """A user rg config that would hide YAML files and fold case."""
    rgconfig = tmp_path_factory.mktemp("rgcfg") / "rgconfig"
    rgconfig.write_text("--glob=!*.yaml\n--ignore-case\n")
    yield from _swap_env("RIPGREP_CONFIG_PATH", str(rgconfig))


@pytest.mark.parametrize("key", ["hidden_yaml", "hidden_md"])
def test_hidden_dirs_are_searched_without_a_user_rg_config(
    dotfiles_tree, key, no_rg_config
):
    # Arrange
    root = dotfiles_tree["systemd"].parents[1]
    # Act
    _execute(root, OLD, NEW)
    # Assert
    assert dotfiles_tree[key].read_text() == f"claude --add-dir {NEW}\n"


def test_user_rg_config_does_not_change_what_is_renamed(
    dotfiles_tree, hostile_rg_config
):
    # Arrange
    root = dotfiles_tree["systemd"].parents[1]
    # Act
    _execute(root, OLD, NEW)
    # Assert
    assert dotfiles_tree["hidden_yaml"].read_text() == f"claude --add-dir {NEW}\n"


def test_summary_counts_every_text_file(dotfiles_tree):
    # Arrange
    root = dotfiles_tree["systemd"].parents[1]
    # Act
    result = preview_rename(OLD, NEW, directory=str(root))
    # Assert
    assert result.summary["content_files"] == len(dotfiles_tree)


def test_pattern_starting_with_dash_is_not_taken_as_an_option(tmp_path):
    # Arrange
    target = tmp_path / "spec.yaml"
    target.write_text(LINE)
    # Act
    _execute(tmp_path, f"--add-dir {OLD}", f"--add-dir {NEW}")
    # Assert
    assert target.read_text() == f"claude --add-dir {NEW}\n"


@pytest.fixture
def mixed_tree(tmp_path: Path) -> Path:
    (tmp_path / "notes.txt").write_text("old_name here\n")
    (tmp_path / "blob.bin").write_bytes(b"old_name\x00\x01\x02")
    (tmp_path / "latin1.txt").write_bytes("old_name caf\xe9\n".encode("latin-1"))
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/dep.js").write_text("old_name\n")
    return tmp_path


def _reasons(result) -> dict[str, str]:
    return {Path(s["path"]).name: s["reason"] for s in result.skipped}


def test_binary_file_is_reported_as_skipped(mixed_tree):
    # Arrange
    # Act
    result = preview_rename("old_name", "new_name", directory=str(mixed_tree))
    # Assert
    assert _reasons(result)["blob.bin"] == "binary"


def test_binary_file_is_left_byte_identical(mixed_tree):
    # Arrange
    blob = mixed_tree / "blob.bin"
    before = blob.read_bytes()
    # Act
    _execute(mixed_tree, "old_name", "new_name")
    # Assert
    assert blob.read_bytes() == before


def test_non_utf8_file_is_reported_not_corrupted(mixed_tree):
    # Arrange
    latin1 = mixed_tree / "latin1.txt"
    before = latin1.read_bytes()
    # Act
    result = _execute(mixed_tree, "old_name", "new_name")
    # Assert
    assert (_reasons(result)["latin1.txt"], latin1.read_bytes()) == (
        "not_utf8",
        before,
    )


def test_default_excluded_dir_is_reported(mixed_tree):
    # Arrange
    # Act
    result = preview_rename("old_name", "new_name", directory=str(mixed_tree))
    # Assert
    assert _reasons(result)["node_modules"] == "excluded"


def test_summary_carries_skip_count_by_reason(mixed_tree):
    # Arrange
    # Act
    result = preview_rename("old_name", "new_name", directory=str(mixed_tree))
    # Assert
    assert result.summary["skipped_by_reason"] == {
        "binary": 1,
        "excluded": 1,
        "not_utf8": 1,
    }


def test_too_large_file_is_reported(tmp_path):
    # Arrange
    (tmp_path / "big.log").write_text("old_name\n" * 10)
    # Act
    result = preview_rename(
        "old_name", "new_name", directory=str(tmp_path), max_file_bytes=16
    )
    # Assert
    assert _reasons(result)["big.log"] == "too_large"


@pytest.fixture
def repo_with_ignored_runtime(tmp_path: Path) -> Path:
    (tmp_path / ".gitignore").write_text("runtime/\n")
    (tmp_path / "runtime").mkdir()
    (tmp_path / "runtime/state.log").write_text("old_name\n")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden/spec.yaml").write_text("old_name\n")
    for argv in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(tmp_path), *argv], check=True)
    return tmp_path


def test_gitignored_dir_is_reported_not_edited(repo_with_ignored_runtime):
    # Arrange
    root = repo_with_ignored_runtime
    # Act
    result = _execute(root, "old_name", "new_name")
    # Assert
    assert (
        _reasons(result)["runtime"],
        (root / "runtime/state.log").read_text(),
        (root / ".hidden/spec.yaml").read_text(),
    ) == ("gitignored", "old_name\n", "new_name\n")


def test_root_under_a_dir_named_like_an_exclude_still_works(tmp_path):
    # Arrange
    root = tmp_path / "archive" / "proj"
    root.mkdir(parents=True)
    target = root / "a.py"
    target.write_text("old_name\n")
    # Act
    _execute(root, "old_name", "new_name")
    # Assert
    assert target.read_text() == "new_name\n"


# --- CLI surface -----------------------------------------------------------

click = pytest.importorskip("click")
from click.testing import CliRunner
from scitex_dev._cli._root import main


def test_quiet_mode_prints_one_line_skip_warning(mixed_tree):
    # Arrange
    argv = ["rename-symbols", "old_name", "new_name", "--root", str(mixed_tree)]
    # Act
    result = CliRunner().invoke(main, [*argv, "--dry-run", "-q"])
    # Assert
    assert (
        "warning: skipped 3 paths (binary: 1, excluded: 1, not_utf8: 1)"
        in result.output
    )


def test_json_mode_lists_skipped_paths(mixed_tree):
    # Arrange
    argv = ["rename-symbols", "old_name", "new_name", "--root", str(mixed_tree)]
    # Act
    result = CliRunner().invoke(main, [*argv, "--dry-run", "--json"])
    # Assert
    payload = json.loads(result.stdout)
    names = sorted(Path(s["path"]).name for s in payload["data"]["skipped"])
    assert names == ["blob.bin", "latin1.txt", "node_modules"]


# --- unusual file names ----------------------------------------------------


@pytest.fixture(
    params=[b"line\nbreak.txt", b"caf\xe9.txt"], ids=["line-break", "not-utf8"]
)
def oddly_named_file(tmp_path, request) -> Iterator[Path]:
    path = tmp_path / os.fsdecode(request.param)
    path.write_text("old_name\n")
    yield path
    # A GitHub runner cannot delete a name that is not UTF-8. It then stops cleaning, so one
    # such file keeps the temporary files of every later job on that machine.
    path.unlink()


def test_rename_reaches_a_file_with_an_unusual_name(oddly_named_file):
    # Arrange
    root = oddly_named_file.parent
    # Act
    _execute(root, "old_name", "new_name")
    # Assert
    assert oddly_named_file.read_text() == "new_name\n"


def test_json_preview_lists_a_file_with_an_unusual_name(oddly_named_file):
    # Arrange
    root = str(oddly_named_file.parent)
    argv = ["rename-symbols", "old_name", "new_name", "--root", root]
    # Act
    result = CliRunner().invoke(main, [*argv, "--dry-run", "--json"])
    # Assert
    files = [entry["file"] for entry in json.loads(result.stdout)["data"]["contents"]]
    assert files == [str(oddly_named_file)]
