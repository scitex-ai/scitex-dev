"""Tests for `_import_probe.py`: the verdict on an import that failed."""

from __future__ import annotations

import pytest
from scitex_dev.testing._import_probe import judge, probe

SISTERS = frozenset({"json"})


def _error_of(source):
    """The error that running ``source`` raises."""
    try:
        exec(source, {"__name__": "sample"})
    except BaseException as e:
        return e
    raise AssertionError("nothing was raised")


@pytest.mark.parametrize(
    ("source", "verdict"),
    [
        ("import json.gone", ("gone", "json.gone")),
        ("from json import gone", ("gone", "json:gone")),
        ("import email.gone", ("unknown", "ModuleNotFoundError: No module named")),
        ("import no_such_package.x", ("unknown", "no_such_package is not installed")),
        ("raise ImportError('needs a key')", ("unknown", "ImportError: needs a key")),
    ],
)
def test_only_a_missing_part_of_a_sister_is_gone(source, verdict):
    # Arrange: `json` stands for an installed sister, `email` for another package
    error = _error_of(source)
    # Act
    word, detail = judge(error, SISTERS)
    # Assert
    assert (word, detail[: len(verdict[1])]) == verdict


def test_the_first_error_behind_a_message_of_its_own_is_used():
    # Arrange
    error = _error_of(
        "try:\n    import json.gone\n"
        "except ImportError as e:\n    raise ImportError('install it') from e\n"
    )
    # Act
    verdict = judge(error, SISTERS)
    # Assert
    assert verdict == ("gone", "json.gone")


def test_a_circular_import_is_not_a_gone_name():
    # Arrange: the name exists, it is only not there yet
    error = ImportError(
        "cannot import name 'x' from partially initialized module 'json' "
        "(most likely due to a circular import)",
        name="json",
    )
    # Act
    verdict, _ = judge(error, SISTERS)
    # Assert
    assert verdict == "unknown"


def test_a_submodule_counts_as_a_name():
    # Arrange
    module, name = "json", "decoder"
    # Act
    verdict = probe(module, name, SISTERS)
    # Assert
    assert verdict == ("ok", "")


# EOF
