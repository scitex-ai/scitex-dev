#!/usr/bin/env python3
"""What happens when a public name of a package cannot be loaded.

Each test uses a real small package in ``tmp_path`` whose submodules load on
demand. The library that is "not installed" is one that does not exist.
"""

from __future__ import annotations

import importlib
import sys

import pytest
from scitex_dev._cli.audit._summary._mcp_parity import (
    _check_api_parity,
    _python_api_names,
)
from scitex_dev._core.introspect import introspect_package
from scitex_dev._core.load_members import import_or_none, load_members
from scitex_dev._docs.docs import get_docs, search_docs

PACKAGE = "scitex_lazydemo"
LAZY_INIT = '''"""A demo package."""
import importlib

__all__ = ["app", "core", "run"]


def run():
    """Do the work."""


def __getattr__(name):
    if name in ("app", "core"):
        return importlib.import_module(f"{__name__}.{name}")
    raise AttributeError(name)
'''
CORE = '''"""The core."""
__all__ = ["start"]


def start():
    """Start it."""
'''
MISSING_EXTRA = "import library_that_is_not_installed\n"
# As scitex_sdk.app does it: the message has no module name of its own.
GUARDED_EXTRA = (
    "try:\n"
    "    import library_that_is_not_installed\n"
    "except ImportError as e:\n"
    "    raise ImportError('the app requires a library') from e\n"
)
OWN_MODULE_GONE = f"from {PACKAGE}._gone import something\n"
OWN_NAME_GONE = f"from {PACKAGE}.core import no_such_function\n"
OWN_FAILURE_GUARDED = (
    f"try:\n    import {PACKAGE}._gone\n"
    "except ImportError as e:\n"
    "    raise ImportError('install the extra') from None\n"
)
MISSING = [MISSING_EXTRA, GUARDED_EXTRA]
BROKEN = [OWN_MODULE_GONE, OWN_NAME_GONE, OWN_FAILURE_GUARDED]


@pytest.fixture
def make_package(tmp_path):
    """Write the package with the given source of its submodule ``app``."""

    def forget():
        for name in list(sys.modules):
            if name.partition(".")[0] == PACKAGE:
                del sys.modules[name]

    def make(app: str, init: str = LAZY_INIT):
        folder = tmp_path / PACKAGE
        folder.mkdir()
        (folder / "__init__.py").write_text(init)
        (folder / "core.py").write_text(CORE)
        (folder / "app.py").write_text(app)
        importlib.invalidate_caches()

    sys.path.insert(0, str(tmp_path))
    yield make
    sys.path.remove(str(tmp_path))
    forget()


def _docs(**selection):
    return get_docs(
        **selection,
        _discover_fn=lambda: {"json": "json", "scitex-lazydemo": PACKAGE},
        _root_fn=lambda name: None,
        _sphinx_fn=lambda name: None,
    )


@pytest.mark.parametrize("app", MISSING)
def test_submodule_without_its_dependency_is_listed_as_unavailable(make_package, app):
    # Arrange
    make_package(app)
    # Act
    entry = introspect_package(PACKAGE)["modules"]["app"]
    # Assert
    assert entry["type"] == "unavailable"


@pytest.mark.parametrize(
    "app, reason",
    [
        (MISSING_EXTRA, "No module named 'library_that_is_not_installed'"),
        (GUARDED_EXTRA, "the app requires a library"),
    ],
)
def test_reason_is_in_the_description(make_package, app, reason):
    # Arrange
    make_package(app)
    # Act
    entry = introspect_package(PACKAGE)["modules"]["app"]
    # Assert
    assert reason in entry["description"]


@pytest.mark.parametrize("app", MISSING)
def test_the_other_names_are_still_described(make_package, app):
    # Arrange
    make_package(app)
    # Act
    modules = introspect_package(PACKAGE)["modules"]
    # Assert
    assert (modules["core"]["type"], modules["run"]["type"]) == ("module", "function")


@pytest.mark.parametrize("app", BROKEN)
def test_broken_import_of_the_package_itself_raises(make_package, app):
    # Arrange
    make_package(app)

    # Act
    def act():
        return introspect_package(PACKAGE)

    # Assert
    with pytest.raises(ImportError):
        act()


def test_name_in_all_that_does_not_exist_is_listed_as_unavailable(make_package):
    # Arrange
    make_package(CORE, init='__all__ = ["absent"]\n')
    # Act
    entry = introspect_package(PACKAGE)["modules"]["absent"]
    # Assert
    assert entry["type"] == "unavailable"


def test_package_that_is_not_installed_gives_none():
    # Arrange
    name = "library_that_is_not_installed.part"
    # Act
    module = import_or_none(name)
    # Assert
    assert module is None


def test_package_whose_dependency_is_missing_gives_none(make_package):
    # Arrange
    make_package(CORE, init=MISSING_EXTRA)
    # Act
    module = import_or_none(PACKAGE)
    # Assert
    assert module is None


def test_package_that_imports_a_module_it_does_not_have_raises(make_package):
    # Arrange
    make_package(CORE, init=OWN_MODULE_GONE)

    # Act
    def act():
        return import_or_none(PACKAGE)

    # Assert
    with pytest.raises(ModuleNotFoundError, match="_gone"):
        act()


def test_failure_of_another_package_is_not_our_own(make_package):
    # Arrange
    make_package(OWN_MODULE_GONE)
    module = importlib.import_module(PACKAGE)
    # Act
    _, left_out = load_members(module, ["app"], package="scitex_other")
    # Assert
    assert list(left_out) == ["app"]


def test_docs_of_all_packages_name_the_broken_one(make_package):
    # Arrange
    make_package(OWN_MODULE_GONE)
    # Act
    result = _docs()
    # Assert
    assert "_gone" in result["scitex-lazydemo"]["error"]


def test_docs_of_all_packages_go_on_after_a_broken_one(make_package):
    # Arrange
    make_package(OWN_MODULE_GONE)
    # Act
    result = _docs(packages=["scitex-lazydemo", "json"])
    # Assert
    assert result["json"]["package"] == "json"


def test_docs_of_one_broken_package_raise(make_package):
    # Arrange
    make_package(OWN_MODULE_GONE)

    # Act
    def act():
        return _docs(package="scitex-lazydemo")

    # Assert
    with pytest.raises(ImportError, match="_gone"):
        act()


def test_search_finds_the_unavailable_submodule_with_its_reason(make_package):
    # Arrange
    make_package(MISSING_EXTRA)
    # Act
    found = search_docs(
        "app",
        package="scitex-lazydemo",
        _get_one_fn=lambda name: introspect_package(PACKAGE),
    )
    # Assert
    assert found[0]["title"].startswith("Left out: ModuleNotFoundError")


@pytest.mark.parametrize("app", MISSING)
def test_parity_reads_the_other_names(make_package, app):
    # Arrange
    make_package(app)
    # Act
    names = _python_api_names("scitex-lazydemo")
    # Assert
    assert names == {"run", "core_start"}


def test_parity_says_which_name_it_did_not_read(make_package, capsys):
    # Arrange
    make_package(MISSING_EXTRA)
    # Act
    _python_api_names("scitex-lazydemo")
    # Assert
    assert (
        "[left-out] scitex-lazydemo: §6 did not read app (" in capsys.readouterr().err
    )


def test_parity_reports_a_broken_import_as_violation(make_package, tmp_path):
    # Arrange
    make_package(OWN_MODULE_GONE)
    found = []
    # Act
    _check_api_parity("scitex-lazydemo", {"lazydemo_run"}, found, repo=tmp_path)
    # Assert
    assert [(v.rule, "_gone" in v.message) for v in found] == [("§6", True)]


if __name__ == "__main__":
    import os

    pytest.main([os.path.abspath(__file__)])
