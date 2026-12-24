"""Tests for `_check_umbrella_submodules.py` (PS-238), on real small packages."""

from __future__ import annotations

import pytest
from scitex_dev._cli.audit._project._check_umbrella_submodules import (
    check_ps238_umbrella_submodules,
)
from scitex_dev._cli.audit._project._registry import RULES
from scitex_dev._cli.audit._project._violation import Violation


@pytest.fixture
def findings(tmp_path):
    """Write one source file of a package and return its PS-238 lines."""

    def run(source, *, name="scitex-leaf", file="mod.py", config=""):
        package = tmp_path / "src" / name.replace("-", "_")
        target = package / file
        target.parent.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        target.write_text(source)
        (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n')
        if config:
            (tmp_path / ".scitex" / "dev").mkdir(parents=True)
            (tmp_path / ".scitex" / "dev" / "config.yaml").write_text(config)
        out: list = []
        check_ps238_umbrella_submodules(tmp_path, name, Violation, out)
        return [(v.severity, v.where.rpartition(":")[2]) for v in out]

    return run


def test_an_import_inside_a_function_is_a_warning(findings):
    # Arrange
    source = "def f():\n    from scitex.utils._notify import notify\n"
    # Act
    found = findings(source)
    # Assert
    assert found == [("W", "2")]


def test_a_part_taken_from_the_umbrella_is_found(findings):
    # Arrange
    source = "def f():\n    from scitex import io\n"
    # Act
    found = findings(source)
    # Assert
    assert found == [("W", "2")]


def test_a_name_given_as_text_is_found(findings):
    # Arrange
    source = 'git = try_import_optional("scitex.git")\n'
    # Act
    found = findings(source)
    # Assert
    assert found == [("W", "1")]


def test_two_names_on_one_line_are_one_finding(findings):
    # Arrange
    source = "def f():\n    from scitex.io import load, save\n"
    # Act
    found = findings(source)
    # Assert
    assert found == [("W", "2")]


def test_a_module_level_import_is_left_to_pa304(findings):
    # Arrange
    source = "from scitex.io import load\n"
    # Act
    found = findings(source)
    # Assert
    assert found == []


@pytest.mark.parametrize(
    "source",
    [
        "def f():\n    import scitex\n",
        "def f():\n    from scitex import __version__\n",
        "def f():\n    from scitex_io import load\n",
    ],
)
def test_an_import_that_names_no_part_is_accepted(findings, source):
    # Arrange
    text = source
    # Act
    found = findings(text)
    # Assert
    assert found == []


def test_the_umbrella_may_import_its_own_parts(findings):
    # Arrange
    source = "def f():\n    from scitex.io import load\n"
    # Act
    found = findings(source, name="scitex")
    # Assert
    assert found == []


def test_an_example_may_use_the_umbrella(findings):
    # Arrange
    source = "def f():\n    from scitex.io import load\n"
    # Act
    found = findings(source, file="examples/show.py")
    # Assert
    assert found == []


def test_a_line_exempted_with_a_reason_is_left_out(findings):
    # Arrange
    config = (
        "audit:\n  exemptions:\n    PS-238:\n"
        "      - path: src/scitex_leaf/mod.py\n        line: 2\n"
        "        reason: the umbrella itself is audited here\n"
    )
    # Act
    found = findings("def f():\n    from scitex.io import load\n", config=config)
    # Assert
    assert found == []


def test_an_exemption_without_a_reason_is_an_error(findings):
    # Arrange
    config = (
        "audit:\n  exemptions:\n    PS-238:\n"
        "      - path: src/scitex_leaf/mod.py\n        line: 2\n"
    )
    # Act
    found = findings("def f():\n    from scitex.io import load\n", config=config)
    # Assert
    assert [severity for severity, _ in found] == ["E", "W"]


def test_the_rule_says_since_when_it_warns():
    # Arrange
    rule = RULES["PS-238"]
    # Act
    told = "Warning since 2026-12-24" in rule.message
    # Assert
    assert (rule.severity, told) == ("W", True)


# EOF
