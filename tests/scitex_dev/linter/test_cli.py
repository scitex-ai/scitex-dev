"""Standalone and mounted linter help preserve executable command paths."""

import json

import click
import pytest
from click.testing import CliRunner

from scitex_dev.linter.cli import main, main_group


@pytest.mark.parametrize("args", [[], ["--help"], ["validate-files", "--help"], ["list-rules", "--help"], ["list-rules-all", "--help"]])
def test_standalone_examples_do_not_repeat_linter(args, capsys):
    # Arrange
    # Act
    main(args)
    output = capsys.readouterr().out
    # Assert
    assert "$ scitex-dev linter " in output and "linter linter" not in output


@pytest.mark.parametrize("prefix", ["scitex-dev", "scitex dev"])
def test_mounted_help_preserves_program_prefix(prefix):
    # Arrange
    root = click.Group()
    root.add_command(main_group, "linter")
    # Act
    result = CliRunner().invoke(root, ["linter", "--help"], prog_name=prefix)
    # Assert
    assert f"$ {prefix} linter validate-files src/" in result.output


def test_standalone_list_rules_json_remains_structured(capsys):
    # Arrange
    # Act
    code = main(["list-rules", "--json"])
    output = json.loads(capsys.readouterr().out)
    # Assert
    assert code == 0 and output and all("id" in rule for rule in output)


def test_standalone_unknown_command_still_refuses():
    # Arrange
    # Act
    code = main(["unknown-owned-test-command"])
    # Assert
    assert code == 2


@pytest.fixture
def two_trees(tmp_path):
    """A clean tree and one with an error (raw ``unittest.mock`` import)."""
    clean, faulty = tmp_path / "clean", tmp_path / "faulty"
    clean.mkdir()
    faulty.mkdir()
    (clean / "__init__.py").write_text("")
    (faulty / "test_x.py").write_text("import unittest.mock\n")
    return str(clean), str(faulty)


def test_validate_files_reports_several_paths_in_one_document(two_trees):
    # Arrange
    clean, faulty = two_trees
    # Act
    result = CliRunner().invoke(main_group, ["validate-files", faulty, clean, "--json"])
    # Assert
    assert [k for k in json.loads(result.stdout) if k != "_meta"] == [
        f"{faulty}/test_x.py"
    ], result.output


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_validate_files_exits_with_the_worst_of_several_paths(two_trees, order):
    # Arrange
    paths = [two_trees[i] for i in order]
    # Act
    result = CliRunner().invoke(main_group, ["validate-files", *paths])
    # Assert
    assert (result.exit_code, "test_x.py" in result.output) == (2, True)


@pytest.mark.parametrize("paths", [(".", "pkg/task.py"), ("pkg/task.py", ".")])
def test_validate_files_uses_the_nearest_path_in_any_order(tmp_path, paths):
    # Arrange
    table = "[tool.scitex-dev.linter]\n"
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pyproject.toml").write_text(table + 'disable = ["STX-S002"]\n')
    (tmp_path / "pkg/pyproject.toml").write_text(table + 'severity = "info"\n')
    (tmp_path / "pkg/task.py").write_text("x = 1\n")
    named = [str(tmp_path / path) for path in paths]
    # Act
    result = CliRunner().invoke(main_group, ["validate-files", *named])
    # Assert
    assert "STX-S002" in result.output, result.output


def test_the_old_name_of_mcp_install_leads_to_mcp_install():
    # Arrange
    from scitex_dev.linter.cli import _rewrite_argv

    # Act
    words = _rewrite_argv(["mcp", "installation"])
    # Assert
    assert words == ["mcp", "install"]
