"""Tests for `_sister_imports.py`: which imports of a source tree are listed."""

from __future__ import annotations

import pytest
from scitex_dev._ecosystem._sister_imports import imports_of_sisters, is_sister


@pytest.fixture
def listed(tmp_path):
    """Write the source of `scitex_leaf` and return what is listed for it."""
    package = tmp_path / "src" / "scitex_leaf"
    package.mkdir(parents=True)

    def run(source):
        (package / "__init__.py").write_text(source)
        return imports_of_sisters(tmp_path)

    return run


@pytest.mark.parametrize(
    ("source", "key"),
    [
        ("import scitex_x.y\n", "scitex_x.y"),
        ("def f():\n    from scitex_x import y as z\n", "scitex_x:y"),
        ("from scitex_x import *\n", "scitex_x"),
        ("import figrecipe\n", "figrecipe"),
        ('try_import_optional("scitex_x", "y", pkg="p")\n', "scitex_x:y"),
        ('importlib.import_module("scitex_x.y", "scitex_x")\n', "scitex_x.y"),
        ('__import__("scitex_x")\n', "scitex_x"),
    ],
)
def test_an_import_of_a_sister_is_listed(listed, source, key):
    # Arrange
    text = source
    # Act
    keys = [item.key for item in listed(text).found]
    # Assert
    assert keys == [key]


@pytest.mark.parametrize(
    "source",
    [
        "import numpy\n",
        "from . import scitex_x\n",
        "import scitex_leaf.y\n",
        "import_module(name)\n",
        'import_module(".y", "scitex_x")\n',
        'text = "import scitex_x"\n',
    ],
)
def test_anything_else_is_not_listed(listed, source):
    # Arrange
    text = source
    # Act
    found = listed(text).found
    # Assert
    assert found == []


def test_another_place_in_the_same_sister_is_a_replacement(listed):
    # Arrange
    source = (
        "try:\n    from scitex_x.new import y\n"
        "except ImportError:\n    from scitex_x.old import y\n"
    )
    # Act
    pairs = {item.key: item.replacements for item in listed(source).found}
    # Assert
    assert pairs == {
        "scitex_x.new:y": ("scitex_x.old:y",),
        "scitex_x.old:y": ("scitex_x.new:y",),
    }


@pytest.mark.parametrize(
    "handler",
    [
        "except ImportError:\n    from scitex_z import y\n",
        "except ImportError:\n    from scitex_x.old import other\n",
        "except KeyError:\n    from scitex_x.old import y\n",
    ],
)
def test_another_sister_name_or_error_is_no_replacement(listed, handler):
    # Arrange
    source = "try:\n    from scitex_x.new import y\n" + handler
    # Act
    found = listed(source).found
    # Assert
    assert [item.replacements for item in found] == [(), ()]


@pytest.mark.parametrize(
    ("source", "key"),
    [
        ("import scitex_leaf.y\n", "scitex_leaf.y"),
        ("from . import y\n", "scitex_leaf.sub:y"),
        ("from .m import y\n", "scitex_leaf.sub.m:y"),
        ("from .. import y\n", "scitex_leaf:y"),
        ("from ..m import *\n", "scitex_leaf.m"),
    ],
)
def test_an_own_import_is_listed_when_asked_for(tmp_path, source, key):
    # Arrange
    module = tmp_path / "src" / "scitex_leaf" / "sub" / "module.py"
    module.parent.mkdir(parents=True)
    module.write_text(source)
    # Act
    found = imports_of_sisters(tmp_path, own_too=True).found
    # Assert
    assert [(item.key, item.own) for item in found] == [(key, True)]


def test_a_third_party_package_is_no_sister():
    # Arrange
    name = "scikit_learn"
    # Act
    answer = is_sister(name)
    # Assert
    assert answer is False


# EOF
