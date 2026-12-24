"""Tests for `_gone_imports_gate.py`: the generated test, written and run."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import click
import pytest
import scitex_dev
from click.testing import CliRunner
from scitex_dev._cli.ecosystem._cmds._gone_imports_gate import FILE_NAME
from scitex_dev._cli.ecosystem._cmds._install_cross_package_gate import register

DEV_SRC = Path(scitex_dev.__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path):
    """A leaf whose only import of a sister is a name given as text."""
    root = tmp_path / "leaf"
    package = root / "src" / "scitex_leaf"
    package.mkdir(parents=True)
    (root / "pyproject.toml").write_text('[project]\nname = "scitex-leaf"\n')
    (package / "__init__.py").write_text(
        'x = try_import_optional("scitex_sister.gone")\n'
    )
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    return root


def _install(repo, *options):
    group = click.Group()
    register(group)
    command = ["install-cross-package-gate", "scitex-leaf", "--path", str(repo)]
    return CliRunner().invoke(group, [*command, *options])


def _written(repo):
    return repo / "tests" / "integration" / FILE_NAME


def _run(repo, *installed):
    """Outcome line of the generated test, with ``installed`` sisters."""
    site = repo.parent / "site"
    for name in installed:
        (site / name).mkdir(parents=True)
        (site / name / "__init__.py").write_text("")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]
        + ["--rootdir", str(repo), str(_written(repo))],
        env={
            **{k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")},
            "PYTHONPATH": os.pathsep.join([str(DEV_SRC), str(site)]),
        },
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.stdout


def test_the_test_is_written_also_when_ps140_needs_no_gate(repo):
    # Arrange
    gate = _written(repo).with_name("test_cross_package_imports.py")
    # Act
    result = _install(repo)
    # Assert
    assert (result.exit_code, _written(repo).exists(), gate.exists()) == (
        0,
        True,
        False,
    ), result.output


def test_the_test_is_written_beside_the_ps140_gate(repo):
    # Arrange
    (repo / "src" / "scitex_leaf" / "__init__.py").write_text("import scitex_sister\n")
    # Act
    _install(repo)
    # Assert
    assert sorted(p.name for p in _written(repo).parent.iterdir()) == [
        "__init__.py",
        "test_cross_package_imports.py",
        FILE_NAME,
    ]


def test_a_package_without_sister_imports_gets_no_test(repo):
    # Arrange
    (repo / "src" / "scitex_leaf" / "__init__.py").write_text("import json\n")
    # Act
    _install(repo)
    # Assert
    assert not (repo / "tests").exists()


def test_dry_run_writes_nothing(repo):
    # Arrange
    option = "--dry-run"
    # Act
    result = _install(repo, option)
    # Assert
    assert (FILE_NAME in result.output, (repo / "tests").exists()) == (True, False)


def test_a_handwritten_file_is_kept_with_force(repo):
    # Arrange
    _written(repo).parent.mkdir(parents=True)
    _written(repo).write_text("# mine\n")
    # Act
    _install(repo, "--force")
    # Assert
    assert _written(repo).read_text() == "# mine\n"


def test_force_writes_an_older_generated_file_anew(repo):
    # Arrange
    _install(repo)
    current = _written(repo).read_text()
    _written(repo).write_text(current + "# older\n")
    # Act
    _install(repo, "--force")
    # Assert
    assert _written(repo).read_text() == current


def test_the_written_test_fails_on_a_gone_import(repo):
    # Arrange
    _install(repo)
    # Act
    output = _run(repo, "scitex_sister")
    # Assert
    assert "1 failed, 2 passed" in output, output


def test_the_written_test_shows_a_sister_that_is_not_installed(repo):
    # Arrange
    _install(repo)
    # Act
    output = _run(repo)
    # Assert
    assert "not checked: scitex_sister is not installed (scitex_sister.gone)" in output


# EOF
