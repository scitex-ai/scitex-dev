"""STX-TQ008 — a size limit in a test must not leave cut ``.pyc`` files."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scitex_dev._cli.audit._api._checks._test_quality import _audit_test_quality
from scitex_dev.linter.checker import lint_source

# Put together here, so this file does not trip the rule it tests.
LIMIT = "resource.setrlimit(resource.RLIMIT_" + "FSIZE, (20_000, 20_000))\n"
GUARD = "sys.dont_write_bytecode = True\n"
IMPORTS = "import resource, sys\n"


def _lines(source: str, filepath: str = "/repo/tests/test_full_disk.py") -> list[int]:
    return [
        issue.line
        for issue in lint_source(source, filepath=filepath)
        if issue.rule.id == "STX-TQ008"
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(IMPORTS + LIMIT, [2], id="plain"),
        pytest.param(IMPORTS + LIMIT + GUARD, [2], id="guard-too-late"),
        pytest.param(IMPORTS + LIMIT + LIMIT, [2], id="one-finding-per-program"),
        pytest.param(
            "from resource import *\n" + LIMIT.replace("resource.", ""),
            [2],
            id="names-imported-directly",
        ),
        pytest.param(
            IMPORTS + f"def quiet():\n    {GUARD}def full():\n    {LIMIT}",
            [5],
            id="guard-in-another-function",
        ),
        pytest.param(f'CODE = """\n{LIMIT}"""\n', [1], id="program-in-a-string"),
        pytest.param(
            f'CODE = f"""\n{{start}}\n{LIMIT}{{call}}\n"""\n', [1], id="in-an-f-string"
        ),
        pytest.param(
            f'CODE = """\n{GUARD}"""\nOTHER = """\n{LIMIT}"""\n',
            [4],
            id="guard-in-another-program",
        ),
    ],
)
def test_size_limit_without_the_guard_is_found(source, expected):
    # Arrange
    filepath = "/repo/tests/test_full_disk.py"
    # Act
    lines = _lines(source, filepath)
    # Assert
    assert lines == expected


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(IMPORTS + GUARD + LIMIT, id="plain"),
        pytest.param(
            IMPORTS + GUARD + f"def full():\n    {LIMIT}", id="guard-for-the-module"
        ),
        pytest.param(f'CODE = """\n{GUARD}{LIMIT}"""\n', id="program-in-a-string"),
        pytest.param(
            f'CODE = f"""\n{GUARD}{LIMIT}{{call}}\n"""\n', id="in-an-f-string"
        ),
        pytest.param(
            IMPORTS + f'def full():\n    {LIMIT}ENV = {{"PYTHONDONTWRITEBYTECODE": "1"}}\n',
            id="guard-in-the-environment",
        ),
        pytest.param(
            IMPORTS + f'def full():\n    {LIMIT}ARGS = [sys.executable, "-B"]\n',
            id="guard-as-an-option",
        ),
        pytest.param(
            IMPORTS + LIMIT.replace("FSIZE", "CORE"), id="another-kind-of-limit"
        ),
        pytest.param(
            IMPORTS + LIMIT.strip() + "  # stx-allow: STX-TQ008\n", id="allowed"
        ),
    ],
)
def test_harmless_size_limit_is_not_found(source):
    # Arrange
    filepath = "/repo/tests/test_full_disk.py"
    # Act
    lines = _lines(source, filepath)
    # Assert
    assert lines == []


def test_rule_looks_at_test_files_only():
    # Arrange
    filepath = "/repo/src/pkg/limits.py"
    # Act
    lines = _lines(IMPORTS + LIMIT, filepath)
    # Assert
    assert lines == []


def test_audit_reports_it_under_its_own_rule(tmp_path):
    # Arrange — PA-307 is an error, which would stop packages on an update.
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_full_disk.py").write_text(IMPORTS + LIMIT)
    # Act
    found = _audit_test_quality(tmp_path, "demo", "demo", repo_root=tmp_path)
    # Assert
    assert [violation.rule for violation in found] == ["PA-308"]


def _audit_demo(root: Path, *options: str) -> subprocess.CompletedProcess:
    """Audit a package with nothing to report but the size limit."""
    package = root / "src" / "demo_pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "from __future__ import annotations\n"
        "from importlib.metadata import PackageNotFoundError, version\n"
        "try:\n"
        "    __version__ = version('demo-pkg')\n"
        "except PackageNotFoundError:\n"
        "    __version__ = '0.0.0+local'\n"
        "__all__ = ['__version__']\n"
    )
    (root / "pyproject.toml").write_text('[project]\nname = "demo-pkg"\n')
    (root / "tests").mkdir()
    (root / "tests" / "test_full_disk.py").write_text(IMPORTS + LIMIT)
    command = "-m scitex_dev ecosystem audit-python-apis demo-pkg --path".split()
    return subprocess.run(
        [sys.executable, *command, str(root), *options], capture_output=True, text=True
    )


@pytest.mark.parametrize("options", [(), ("--json",)], ids=["text", "json"])
def test_audit_command_tells_it_and_passes(tmp_path, options):
    # Arrange
    root = tmp_path
    # Act
    done = _audit_demo(root, *options)
    # Assert
    assert (done.returncode, "PA-308" in done.stdout + done.stderr) == (0, True)
