"""Tests for STX-IC001 (vendored copies of registered package icons).

No mocks: real files, the real installed registry (scitex-dev ships its
own icon), and an explicit registry dict where a fixture package is needed.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from scitex_dev import icons
from scitex_dev.linter import _collect
from scitex_dev.linter._dispatch import lint_file
from scitex_dev.linter._svg import lint_svg

OWNER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    '<circle cx="8" cy="8" r="7"/></svg>'
)


def make_project(root: Path, dist_name: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f'[project]\nname = "{dist_name}"\n')
    return root


def owner_registry(tmp_path: Path) -> tuple[dict, Path]:
    """Registry with one fixture package, ``owner-pkg``; returns (registry, icon)."""
    project = make_project(tmp_path / "owner", "owner-pkg")
    assets = project / "src" / "owner_pkg" / "_assets"
    assets.mkdir(parents=True)
    (assets / "icon.svg").write_text(OWNER_SVG)
    (assets / "icon.toml").write_text(
        '[icon]\nlicence = "LicenseRef-Test"\nsource = "scitex"\n'
    )
    record = icons.get(project)
    record = type(record)(**{**record.__dict__, "package": "owner-pkg"})
    return {record.sha256: record}, assets / "icon.svg"


def rule_ids(issues: list) -> list:
    return [i.rule.id for i in issues]


def test_copy_in_other_project_is_flagged(tmp_path):
    # Arrange
    registry, icon = owner_registry(tmp_path)
    consumer = make_project(tmp_path / "consumer", "consumer-pkg")
    copy = consumer / "static" / "owner.svg"
    copy.parent.mkdir(parents=True)
    shutil.copyfile(icon, copy)
    # Act
    issues = lint_svg(copy, registry=registry)
    # Assert
    assert rule_ids(issues) == ["STX-IC001"]


def test_registered_icon_itself_is_not_flagged(tmp_path):
    # Arrange
    registry, icon = owner_registry(tmp_path)
    # Act
    issues = lint_svg(icon, registry=registry)
    # Assert
    assert issues == []


def test_copy_inside_owner_project_is_not_flagged(tmp_path):
    # Arrange
    registry, icon = owner_registry(tmp_path)
    docs_copy = tmp_path / "owner" / "docs" / "icon.svg"
    docs_copy.parent.mkdir(parents=True)
    shutil.copyfile(icon, docs_copy)
    # Act
    issues = lint_svg(docs_copy, registry=registry)
    # Assert
    assert issues == []


def test_unrelated_svg_is_not_flagged(tmp_path):
    # Arrange
    registry, _ = owner_registry(tmp_path)
    consumer = make_project(tmp_path / "consumer", "consumer-pkg")
    other = consumer / "other.svg"
    other.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    # Act
    issues = lint_svg(other, registry=registry)
    # Assert
    assert issues == []


def test_lint_file_flags_copy_of_installed_scitex_dev_icon(tmp_path):
    # Arrange: the real registry, which includes scitex-dev's own icon.
    consumer = make_project(tmp_path / "consumer", "consumer-pkg")
    copy = consumer / "vendored-dev.svg"
    shutil.copyfile(icons.get("scitex-dev").path, copy)
    # Act
    issues = lint_file(str(copy))
    # Assert
    assert "STX-IC001" in rule_ids(issues)


def test_collect_files_includes_svg(tmp_path):
    # Arrange
    (tmp_path / "a.svg").write_text("<svg/>")
    # Act
    files = _collect.collect_files(tmp_path)
    # Assert
    assert tmp_path / "a.svg" in files


# EOF
