"""§6a reads the audited checkout, and says so when it read nothing."""

from __future__ import annotations

import pytest

from scitex_dev._cli.audit._summary._audit import _is_allowed_env, _scan_env_vars
from scitex_dev._cli.audit._summary._env_sources import env_scan_files

PACKAGE = "scitex-notinstalledanywhere"
SOURCE = 'import os\n\nVALUE = os.environ.get("UNKNOWN_BRAND_FOO")\n'


def _checkout(tmp_path, *relative):
    for name in relative:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SOURCE, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "layout", ["src/scitex_notinstalledanywhere", "scitex_notinstalledanywhere"]
)
def test_a_wrong_name_in_the_checkout_is_reported(tmp_path, layout):
    # Arrange
    repo = _checkout(tmp_path, f"{layout}/core.py")
    out: list = []
    # Act
    _scan_env_vars(PACKAGE, out, pkg_allowlist=(), repo_root=repo)
    # Assert
    assert ["UNKNOWN_BRAND_FOO" in v.message for v in out] == [True]


def test_no_source_file_is_a_violation(tmp_path):
    # Arrange
    out: list = []
    # Act
    _scan_env_vars(PACKAGE, out, pkg_allowlist=(), repo_root=tmp_path)
    # Assert
    assert ["no source file found" in v.message for v in out] == [True]


def test_tests_inside_the_package_are_not_read(tmp_path):
    # Arrange
    base = "src/scitex_notinstalledanywhere"
    repo = _checkout(
        tmp_path, f"{base}/core.py", f"{base}/tests/a.py", f"{base}/test_b.py"
    )
    # Act
    names = [path.name for path in env_scan_files(PACKAGE, repo)]
    # Assert
    assert names == ["core.py"]


def test_a_checkout_below_a_folder_named_tests_is_read(tmp_path):
    # Arrange
    repo = _checkout(tmp_path / "tests", "src/scitex_notinstalledanywhere/core.py")
    # Act
    names = [path.name for path in env_scan_files(PACKAGE, repo)]
    # Assert
    assert names == ["core.py"]


def test_an_installed_package_is_read_without_a_checkout():
    # Arrange
    package = "scitex-dev"
    # Act
    names = {path.name for path in env_scan_files(package)}
    # Assert
    assert "_audit.py" in names


@pytest.mark.parametrize(
    "name", ["PGUSER", "CODEX_HOME", "GROQ_API_KEY", "WORLD_SIZE", "INVOCATION_ID"]
)
def test_a_variable_that_another_tool_defines_is_allowed(name):
    # Arrange
    package_allowlist = ()
    # Act
    result = _is_allowed_env(name, package_allowlist)
    # Assert
    assert result is True
