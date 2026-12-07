"""Tests for the retired-logo README scan (report-only, no mocks)."""

from __future__ import annotations

from scitex_dev.icons._brand import find_retired_logo_refs
from scitex_dev.linter._md import lint_md


def test_html_img_of_retired_logo_is_found(tmp_path):
    # Arrange
    readme = tmp_path / "README.md"
    readme.write_text(
        '<p>\n  <img src="docs/scitex-logo-blue-cropped.png" width="400">\n</p>\n'
    )
    # Act
    refs = find_retired_logo_refs(readme)
    # Assert
    assert refs == [(2, "docs/scitex-logo-blue-cropped.png")]


def test_markdown_image_by_url_is_found(tmp_path):
    # Arrange
    readme = tmp_path / "README.md"
    readme.write_text("![SciTeX](https://example.org/docs/scitex-logo-banner.png)\n")
    # Act
    refs = find_retired_logo_refs(readme)
    # Assert
    assert len(refs) == 1


def test_round_icon_is_not_reported(tmp_path):
    # Arrange
    readme = tmp_path / "README.md"
    readme.write_text('<img src="docs/scitex-icon-navy-inverted.png" width="40"/>\n')
    # Act
    refs = find_retired_logo_refs(readme)
    # Assert
    assert refs == []


def test_lint_md_reports_ic002_as_info(tmp_path):
    # Arrange
    readme = tmp_path / "README.md"
    readme.write_text('<img src="docs/scitex-logo.png">\n')
    # Act
    issues = lint_md(readme)
    # Assert
    assert [(i.rule.id, i.rule.severity) for i in issues] == [("STX-IC002", "info")]
