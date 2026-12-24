"""Tests for `register_skills_subcommand` (`_skills_argparse.py`, argparse flavor).

No mocks: builds a REAL `argparse.ArgumentParser` + subparsers tree and
parses argv through it. This module had zero test coverage before the
`dispatch.py` -> `dispatch/` package split (2026-07-11,
CLI-standardization audit pass) -- these are the first tests for it.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

import pytest

from scitex_dev._core.dispatch import register_skills_subcommand


def _make_parser():
    root = argparse.ArgumentParser(prog="scitex-fake-pkg")
    subparsers = root.add_subparsers(dest="command")
    register_skills_subcommand(subparsers, package="scitex-fake-pkg")
    return root


def test_skills_list_parses_without_error():
    # Arrange
    parser = _make_parser()
    # Act
    args = parser.parse_args(["skills", "list"])
    # Assert
    assert args.command == "skills" and args.skills_command == "list"


def test_skills_get_parses_name():
    # Arrange
    parser = _make_parser()
    # Act
    args = parser.parse_args(["skills", "get", "test-selection"])
    # Assert
    assert args.name == "test-selection"


def test_skills_export_dry_run_flag_parses():
    # Arrange
    parser = _make_parser()
    # Act
    args = parser.parse_args(["skills", "export", "--dry-run"])
    # Assert
    assert args.dry_run is True


# --- EXECUTION tests -------------------------------------------------
# The parse-only tests above cannot catch a broken function-local import:
# they never call `args.func`, so the module imports cleanly and the
# failure only appears at RUN time. These tests dispatch through the real
# execution path, which is what regressed when the `dispatch.py` ->
# `dispatch/` split left these imports at the flat-module `..` depth
# (resolving to the non-existent `scitex_dev._core._ecosystem`).


def _make_real_package_parser():
    """Parser bound to `scitex-dev`, which registers a real
    `scitex_dev.skills` entry point, so execution resolves genuine
    skills with no mocking."""
    root = argparse.ArgumentParser(prog="scitex-dev")
    subparsers = root.add_subparsers(dest="command")
    register_skills_subcommand(subparsers, package="scitex-dev")
    return root


def test_skills_list_executes_real_dispatch_path(capsys):
    # Arrange
    parser = _make_real_package_parser()
    args = parser.parse_args(["skills", "list"])
    # Act — the call the parse-only tests never made
    args.func(args)
    # Assert
    assert capsys.readouterr().out.strip()


def test_skills_get_without_name_executes_and_lists(capsys):
    # Arrange
    parser = _make_real_package_parser()
    args = parser.parse_args(["skills", "get"])
    # Act
    args.func(args)
    # Assert
    assert capsys.readouterr().out.strip()


def test_skills_export_dry_run_executes(capsys):
    # Arrange — --dry-run reaches the import sites but writes nothing.
    parser = _make_real_package_parser()
    args = parser.parse_args(["skills", "export", "--dry-run"])
    # Act
    args.func(args)
    # Assert
    assert "Would export" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["list"], "Available skills for scitex-dev:"),
        (["get", "SKILL"], "---"),
        (["export", "--dry-run"], "Would export"),
    ],
)
def test_output_is_plain_and_complete_at_log_level_warning(argv, expected):
    """The log level is for messages about the run, not for its result."""
    # Arrange
    code = (
        "import argparse, sys\n"
        "from scitex_dev._core.dispatch import register_skills_subcommand\n"
        "root = argparse.ArgumentParser(prog='scitex-dev')\n"
        "register_skills_subcommand(root.add_subparsers(), package='scitex-dev')\n"
        "args = root.parse_args(['skills', *sys.argv[1:]])\n"
        "args.func(args)\n"
    )
    # Act
    child = subprocess.run(
        [sys.executable, "-c", code, *argv],
        env={**os.environ, "SCITEX_LOGGING_LEVEL": "WARNING"},
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    # Assert
    assert child.stdout.startswith(expected), child.stderr


def test_skills_backing_module_lives_under_the_package_root():
    """Pin the exact defect: the helpers must resolve `_ecosystem`
    under `scitex_dev`, never under `scitex_dev._core`."""
    # Arrange
    import importlib

    # Act
    real = importlib.import_module("scitex_dev._ecosystem._skills.skills")
    # Assert
    assert real.__name__ == "scitex_dev._ecosystem._skills.skills"


def test_skills_backing_module_is_absent_under_core():
    # Arrange
    import importlib

    # Act
    found = importlib.util.find_spec("scitex_dev._core._ecosystem")
    # Assert
    assert found is None


def _owner_parser(namespace):
    from scitex_dev.cli import register_skills_subcommand

    parser = argparse.ArgumentParser()
    register_skills_subcommand(parser.add_subparsers(), package=namespace)
    return parser


def test_bound_argparse_default_retains_ambiguity_refusal(colliding_skill_providers):
    # Arrange
    import pytest
    from scitex_dev.skill_registry import SkillRegistryError

    namespace, _ = colliding_skill_providers
    args = _owner_parser(namespace).parse_args(["skills", "get", "SKILL"])
    # Act
    # Assert
    with pytest.raises(SkillRegistryError, match="ambiguous skill namespace"):
        args.func(args)


def test_bound_argparse_owner_read_has_no_imports(colliding_skill_providers, capsys):
    # Arrange
    import json

    namespace, marker = colliding_skill_providers
    args = _owner_parser(namespace).parse_args(
        ["skills", "get", "SKILL", "--owner", "scitex-adapter-current", "--json"]
    )
    # Act
    args.func(args)
    # Assert
    assert (
        json.loads(capsys.readouterr().out)["content"], marker.exists(),
        (marker.parent / "state").exists(),
    ) == ("# Current owner\n", False, False)


def test_bound_argparse_owner_without_name_reads_index(colliding_skill_providers, capsys):
    # Arrange
    import json

    namespace, _ = colliding_skill_providers
    args = _owner_parser(namespace).parse_args(
        ["skills", "get", "--owner", "scitex-adapter-archived", "--json"]
    )
    # Act
    args.func(args)
    # Assert
    assert json.loads(capsys.readouterr().out)["content"] == "# Archived owner\n"


def test_bound_argparse_wrong_owner_refuses_without_import(colliding_skill_providers):
    # Arrange
    namespace, marker = colliding_skill_providers
    args = _owner_parser(namespace).parse_args(
        ["skills", "get", "SKILL", "--owner", "scitex-adapter-missing", "--json"]
    )
    exit_code = None
    # Act
    try:
        args.func(args)
    except SystemExit as exc:
        exit_code = exc.code
    # Assert
    assert (exit_code, marker.exists()) == (2, False)


def test_legacy_namespace_without_owner_keeps_named_read(capsys):
    # Arrange
    import json
    from scitex_dev._core.dispatch._skills_argparse import _skills_get

    args = argparse.Namespace(name="SKILL", as_json=True)
    # Act
    _skills_get(args, package="scitex-dev")
    # Assert
    assert json.loads(capsys.readouterr().out)["package"] == "scitex-dev"
