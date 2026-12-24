"""Docs from docstrings, with small real modules in tmp_path."""

from __future__ import annotations

import sys
from functools import partial

import pytest

from scitex_dev._core.introspect import introspect_package
from scitex_dev._docs.docs import _get_one, get_docs, search_docs

LAZY = "introspect_fixture_lazy"
PLAIN = "introspect_fixture_plain"


@pytest.fixture
def installed(tmp_path):
    (tmp_path / f"{LAZY}.py").write_text(
        '"""Has a name that needs a package that is not here."""\n'
        '__all__ = ["needs_more", "works"]\n'
        "def works():\n"
        '    """Say hello."""\n'
        "def __getattr__(name):\n"
        '    if name == "needs_more":\n'
        "        import a_package_that_is_not_installed\n"
        "    raise AttributeError(name)\n"
    )
    (tmp_path / f"{PLAIN}.py").write_text(
        '"""Another package."""\ndef plain_answer():\n    """Answer plainly."""\n'
    )
    saved = sys.path[:]
    sys.path.insert(0, str(tmp_path))
    yield {"fixture-lazy": LAZY, "fixture-plain": PLAIN}
    sys.path[:] = saved
    for name in (LAZY, PLAIN):
        sys.modules.pop(name, None)


def _documented(result) -> list[str]:
    """The names with documentation, without those listed as unavailable."""
    return [n for n, m in result["modules"].items() if m["type"] != "unavailable"]


def test_a_name_that_cannot_be_read_is_named_with_its_reason(installed):
    # Arrange
    module = installed["fixture-lazy"]
    # Act
    result = introspect_package(module)
    # Assert
    assert result["skipped"] == {
        "needs_more": "ModuleNotFoundError: No module named "
        "'a_package_that_is_not_installed'"
    }


def test_the_other_names_of_that_package_are_documented(installed):
    # Arrange
    module = installed["fixture-lazy"]
    # Act
    result = introspect_package(module)
    # Assert
    assert _documented(result) == ["works"]


def test_get_docs_answers_for_every_package(installed):
    # Arrange
    def discover():
        return installed

    # Act
    docs = get_docs(_discover_fn=discover)
    # Assert
    assert [_documented(docs[name]) for name in installed] == [
        ["works"],
        ["plain_answer"],
    ]


def test_search_docs_finds_a_page_of_another_package(installed):
    # Arrange
    def discover():
        return installed

    # Act
    found = search_docs(
        "plain_answer",
        _discover_fn=discover,
        _get_one_fn=partial(_get_one, _discover_fn=discover),
    )
    # Assert
    assert [hit["package"] for hit in found] == ["fixture-plain"]
