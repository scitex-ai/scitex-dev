"""Tests for ``scitex-dev ecosystem icons`` (no mocks — real CliRunner)."""

from __future__ import annotations

import json

from click.testing import CliRunner
from scitex_dev._cli._root import main


def test_icons_list_json_includes_scitex_dev():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "icons", "list", "--json"])
    # Assert
    assert "scitex-dev" in {e["package"] for e in json.loads(result.output)["icons"]}


def test_icons_show_svg_prints_svg_text():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "icons", "show", "dev", "--svg"])
    # Assert
    assert result.output.lstrip().startswith("<svg")


def test_icons_show_unknown_package_exits_two():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "icons", "show", "no_such_icon_pkg_xyz"])
    # Assert
    assert result.exit_code == 2


def test_icons_validate_scitex_dev_exits_zero():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "icons", "validate", "scitex-dev"])
    # Assert
    assert result.exit_code == 0


def test_icons_validate_bad_checkout_exits_one(tmp_path):
    # Arrange
    assets = tmp_path / "src" / "badpkg" / "_assets"
    assets.mkdir(parents=True)
    (assets / "icon.svg").write_text("<svg")
    (assets / "icon.toml").write_text('[icon]\nsource = "scitex"\n')
    runner = CliRunner()
    # Act
    result = runner.invoke(
        main, ["ecosystem", "icons", "validate", "--path", str(tmp_path)]
    )
    # Assert
    assert result.exit_code == 1


# EOF
