"""Tests for `_check_readme_ecosystem.py` (PS-184).

Each test writes a REAL README.md into a temp repo (no mocks) and runs the
check against it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scitex_dev._cli.audit._project._check_readme_ecosystem import (
    README_ECOSYSTEM_RULES,
    check_ps184_readme_ecosystem,
)
from scitex_dev._cli.audit._project._rules import RULES

_HEAD = "# pkg\n\n" + "Intro paragraph long enough to count as a real README. " * 5
_DIAGRAM = '```mermaid\nflowchart LR\n    a["a"] -->|x| b["b"]\n```\n'
_PART_OF = "## Part of SciTeX\n\n`pkg` is part of [SciTeX](https://scitex.ai).\n"


@dataclass
class _StubViolation:
    rule: str
    where: str
    detail: str


def _run(tmp_path: Path, body: str) -> list:
    (tmp_path / "README.md").write_text(_HEAD + "\n\n" + body, encoding="utf-8")
    out: list = []
    check_ps184_readme_ecosystem(tmp_path, _StubViolation, out)
    return out


def test_ps184_silent_on_section_with_diagram_before_part_of(tmp_path):
    # Arrange
    body = "## SciTeX Ecosystem\n\n" + _DIAGRAM + "\n" + _PART_OF
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert out == []


def test_ps184_accepts_legacy_role_in_heading(tmp_path):
    # Arrange
    body = "## Role in SciTeX Ecosystem\n\n" + _DIAGRAM + "\n" + _PART_OF
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert out == []


def test_ps184_fires_when_section_missing(tmp_path):
    # Arrange
    body = _PART_OF
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert [v.rule for v in out] == ["PS-184"]


def test_ps184_fires_when_section_has_no_mermaid(tmp_path):
    # Arrange
    body = "## SciTeX Ecosystem\n\nUsed with scitex-io.\n\n" + _PART_OF
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert "mermaid" in out[0].detail


def test_ps184_fires_when_section_follows_part_of(tmp_path):
    # Arrange
    body = _PART_OF + "\n## SciTeX Ecosystem\n\n" + _DIAGRAM
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert "after `## Part of SciTeX`" in out[0].detail


def test_ps184_mermaid_in_another_section_does_not_count(tmp_path):
    # Arrange — the diagram sits in Architecture, not in the ecosystem section
    body = (
        "## Architecture\n\n"
        + _DIAGRAM
        + "\n## SciTeX Ecosystem\n\nText.\n\n"
        + _PART_OF
    )
    # Act
    out = _run(tmp_path, body)
    # Assert
    assert len(out) == 1


def test_ps184_skips_missing_readme(tmp_path):
    # Arrange
    out: list = []
    # Act
    check_ps184_readme_ecosystem(tmp_path, _StubViolation, out)
    # Assert
    assert out == []


def test_ps184_registered_as_warning():
    # Arrange
    code = README_ECOSYSTEM_RULES[0][0]
    # Act
    rule = RULES[code]
    # Assert
    assert (rule.severity, rule.slug) == ("W", "readme-missing-ecosystem-section")


# EOF
