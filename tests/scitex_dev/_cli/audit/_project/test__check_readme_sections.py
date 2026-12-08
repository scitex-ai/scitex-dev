"""Tests for `_check_readme_sections.py` — PS-110b license closer.

The README template ends the Four Freedoms blockquote with
`>License: <declared license>`; the historical AGPL sentence is also
accepted. Each test writes a REAL README.md into a temp repo (no mocks).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from scitex_dev._cli.audit._project._check_readme_sections import (
    check_readme_sections,
)

_FREEDOMS = (
    ">\n"
    ">0. The freedom to **run** your research anywhere — your machine, your terms.\n"
    ">1. The freedom to **study** how every step works — from raw data to final manuscript.\n"
    ">2. The freedom to **redistribute** your workflows, not just your papers.\n"
    ">3. The freedom to **modify** any module and share improvements with the community.\n"
    ">\n"
)
_AGPL = (
    ">AGPL-3.0 — because we believe research infrastructure deserves the same "
    "freedoms as the software it runs on.\n"
)


@dataclass
class _StubViolation:
    rule: str
    where: str
    detail: str


def _codes(
    tmp_path: Path, closer: str, *, title: str = "Four Freedoms for Scientific Research"
) -> set[str]:
    text = "# pkg\n\n" + ("filler " * 40) + f"\n\n>{title}\n" + _FREEDOMS + closer
    (tmp_path / "README.md").write_text(text, encoding="utf-8")
    out: list = []
    check_readme_sections(tmp_path, _StubViolation, out)
    return {v.rule for v in out}


@pytest.mark.parametrize(
    "title",
    [
        "Four Freedoms for Scientific Research",
        "Four Freedoms for Research",
        "Four Freedoms",
    ],
)
def test_ps110_accepts_current_and_legacy_footer_titles(tmp_path, title):
    # Arrange
    closer = _AGPL
    # Act
    codes = _codes(tmp_path, closer, title=title)
    # Assert
    assert not {"PS-110", "PS-110b"} & codes


def test_ps110b_accepts_template_license_line(tmp_path):
    # Arrange
    closer = ">License: MIT — the package's declared license.\n"
    # Act
    codes = _codes(tmp_path, closer)
    # Assert
    assert "PS-110b" not in codes


def test_ps110b_accepts_historical_agpl_sentence(tmp_path):
    # Arrange
    closer = _AGPL
    # Act
    codes = _codes(tmp_path, closer)
    # Assert
    assert "PS-110b" not in codes


def test_ps110b_fires_without_closer(tmp_path):
    # Arrange
    closer = ""
    # Act
    codes = _codes(tmp_path, closer)
    # Assert
    assert "PS-110b" in codes


@pytest.mark.parametrize(
    "asset",
    ["scitex-icon-navy-inverted.png", "scitex-icon.png", "scitex-logo-blue-cropped.png"],
)
def test_ps112_accepts_round_icon_and_legacy_banner(tmp_path, asset):
    # Arrange
    readme = tmp_path / "README.md"
    readme.write_text(f'<img src="docs/{asset}" alt="SciTeX">\n', encoding="utf-8")
    violations = []

    # Act
    check_readme_sections(tmp_path, _StubViolation, violations)

    # Assert
    assert "PS-112" not in {violation.rule for violation in violations}


# EOF
