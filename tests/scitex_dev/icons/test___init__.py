"""Tests for ``scitex_dev.icons`` (no mocks: real files, real subprocesses)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from scitex_dev import icons

FA_ATTRIBUTION = (
    "Font Awesome Free 6.7.2 by Fonticons, Inc. (https://fontawesome.com), "
    "licensed under CC BY 4.0"
)
GOOD_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<path d="M0 0h512v512H0z"/></svg>'
)


def make_package(
    root: Path,
    name: str = "iconpkg_demo",
    *,
    svg: str = GOOD_SVG,
    meta: str | None = None,
    mono: str | None = None,
) -> Path:
    """Create ``root/<name>/_assets/{icon.svg,icon.toml}`` and return the package dir."""
    pkg = root / name
    assets = pkg / "_assets"
    assets.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (assets / "icon.svg").write_text(svg)
    if meta is None:
        meta = (
            "[icon]\n"
            'licence = "CC-BY-4.0"\n'
            f'attribution = "{FA_ATTRIBUTION}"\n'
            'source = "font-awesome-free"\n'
            'source_version = "6.7.2"\n'
            'name = "box"\n'
            'style = "solid"\n'
        )
    if mono is not None:
        (assets / "icon-mono.svg").write_text(mono)
        meta += 'mono = "icon-mono.svg"\n'
    (assets / "icon.toml").write_text(meta)
    return pkg


def codes(findings: list) -> set:
    return {f["code"] for f in findings}


def test_get_from_package_dir_reads_licence(tmp_path):
    # Arrange
    pkg = make_package(tmp_path)
    # Act
    record = icons.get(pkg)
    # Assert
    assert record.licence == "CC-BY-4.0"


def test_get_from_checkout_finds_src_layout(tmp_path):
    # Arrange
    make_package(tmp_path / "src")
    # Act
    record = icons.get(tmp_path)
    # Assert
    assert record.import_name == "iconpkg_demo"


def test_get_records_sha256_of_icon_file(tmp_path):
    # Arrange
    pkg = make_package(tmp_path)
    # Act
    record = icons.get(pkg)
    # Assert
    assert record.sha256 == icons.sha256_file(pkg / "_assets" / "icon.svg")


def test_validate_good_font_awesome_icon_is_clean(tmp_path):
    # Arrange
    pkg = make_package(tmp_path)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert findings == []


def test_validate_missing_licence_is_error(tmp_path):
    # Arrange
    pkg = make_package(tmp_path, meta='[icon]\nsource = "scitex"\n')
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-004" in codes(findings)


def test_validate_font_awesome_without_attribution_fails(tmp_path):
    # Arrange
    meta = (
        '[icon]\nlicence = "CC-BY-4.0"\nsource = "font-awesome-free"\n'
        'source_version = "6.7.2"\nstyle = "solid"\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-006" in codes(findings)


def test_validate_font_awesome_wrong_licence_fails(tmp_path):
    # Arrange
    meta = (
        f'[icon]\nlicence = "MIT"\nattribution = "{FA_ATTRIBUTION}"\n'
        'source = "font-awesome-free"\nsource_version = "6.7.2"\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-006" in codes(findings)


def test_validate_brand_style_icon_is_refused(tmp_path):
    # Arrange
    meta = (
        f'[icon]\nlicence = "CC-BY-4.0"\nattribution = "{FA_ATTRIBUTION}"\n'
        'source = "font-awesome-free"\nsource_version = "6.7.2"\n'
        'style = "brands"\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-007" in codes(findings)


def test_validate_unknown_source_is_error(tmp_path):
    # Arrange
    pkg = make_package(tmp_path, meta='[icon]\nlicence = "MIT"\nsource = "somewhere"\n')
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-005" in codes(findings)


def test_validate_embedded_image_element_is_error(tmp_path):
    # Arrange
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:xlink="http://www.w3.org/1999/xlink">'
        '<image xlink:href="icon.png"/></svg>'
    )
    pkg = make_package(tmp_path, svg=svg)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-002" in codes(findings)


def test_validate_raster_data_uri_is_error(tmp_path):
    # Arrange
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<rect fill="url(data:image/png;base64,AAAA)"/></svg>'
    )
    pkg = make_package(tmp_path, svg=svg)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-002" in codes(findings)


def test_validate_script_element_is_error(tmp_path):
    # Arrange
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    pkg = make_package(tmp_path, svg=svg)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-003" in codes(findings)


def test_validate_event_handler_attribute_is_error(tmp_path):
    # Arrange
    svg = '<svg xmlns="http://www.w3.org/2000/svg" onload="x()"><path d="M0 0"/></svg>'
    pkg = make_package(tmp_path, svg=svg)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-003" in codes(findings)


def test_validate_non_svg_root_is_error(tmp_path):
    # Arrange
    pkg = make_package(tmp_path, svg="<html><body/></html>")
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-001" in codes(findings)


def test_validate_malformed_xml_is_error(tmp_path):
    # Arrange
    pkg = make_package(tmp_path, svg="<svg")
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-001" in codes(findings)


def test_validate_provisional_is_warning_only(tmp_path):
    # Arrange
    meta = (
        '[icon]\nlicence = "LicenseRef-SciTeX"\nattribution = "SciTeX"\n'
        'source = "scitex"\nprovisional = true\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert icons.is_valid(findings) and codes(findings) == {"ICON-008"}


def test_validate_invalid_mono_variant_is_reported(tmp_path):
    # Arrange
    pkg = make_package(tmp_path, mono="<svg")
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-009" in codes(findings)


def test_validate_unknown_package_reports_not_found():
    # Arrange
    name = "no_such_package_with_an_icon_xyz"
    # Act
    findings = icons.validate(name)
    # Assert
    assert codes(findings) == {"ICON-000"}


def test_scitex_dev_ships_a_valid_icon():
    # Arrange
    name = "scitex-dev"
    # Act
    findings = icons.validate(name)
    # Assert
    assert findings == []


def test_get_accepts_short_scitex_name():
    # Arrange
    short = "dev"
    # Act
    record = icons.get(short)
    # Assert
    assert record.package == "scitex-dev"


def test_catalog_has_schema_and_scitex_dev():
    # Arrange
    expected = "scitex-dev"
    # Act
    data = icons.catalog()
    # Assert
    assert data["schema"] == icons.CATALOG_SCHEMA and expected in {
        e["package"] for e in data["icons"]
    }


def test_list_icons_discovers_installed_dist_without_importing(tmp_path):
    # Arrange: a real installed layout (package + dist-info) on PYTHONPATH,
    # whose __init__ raises, proving discovery never imports it.
    pkg = make_package(tmp_path, name="iconpkg_probe")
    (pkg / "__init__.py").write_text("raise RuntimeError('imported')\n")
    dist_info = tmp_path / "iconpkg_probe-1.2.3.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: iconpkg-probe\nVersion: 1.2.3\n"
    )
    (dist_info / "top_level.txt").write_text("iconpkg_probe\n")
    code = (
        "import json; from scitex_dev import icons; "
        "print(json.dumps({r.package: r.version for r in icons.list_icons()}))"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(tmp_path), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    # Act
    out = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    ).stdout
    # Assert
    assert json.loads(out.strip().splitlines()[-1]).get("iconpkg-probe") == "1.2.3"


def test_record_to_dict_is_json_serialisable(tmp_path):
    # Arrange
    record = icons.get(make_package(tmp_path))
    # Act
    text = json.dumps(record.to_dict())
    # Assert
    assert '"licence": "CC-BY-4.0"' in text


# EOF


def test_validate_stock_art_without_confirmed_licence_fails(tmp_path):
    # Arrange
    meta = (
        '[icon]\nlicence = "LicenseRef-Stock"\nattribution = "stock vendor"\n'
        'source = "third-party-stock"\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-010" in codes(findings)


def test_validate_stock_art_with_confirmed_licence_passes(tmp_path):
    # Arrange
    meta = (
        '[icon]\nlicence = "LicenseRef-Stock"\nattribution = "stock vendor"\n'
        'source = "third-party-stock"\nlicence_confirmed = true\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert findings == []


def test_validate_brand_source_needs_confirmed_licence(tmp_path):
    # Arrange
    meta = (
        '[icon]\nlicence = "LicenseRef-Brand"\nattribution = "owner"\n'
        'source = "third-party-brand"\nlicence_confirmed = "yes"\n'
    )
    pkg = make_package(tmp_path, meta=meta)
    # Act
    findings = icons.validate(pkg)
    # Assert
    assert "ICON-010" in codes(findings)
