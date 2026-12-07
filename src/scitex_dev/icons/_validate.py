"""Validation of a package's declared icon.

Checks, each reported as a finding ``{"level", "code", "message"}``:

- ICON-001  the icon file exists and parses as an SVG document
- ICON-002  vector only: no ``<image>``, no embedded raster ``data:`` URI,
            no ``<foreignObject>``
- ICON-003  no active content (``<script>``, ``on*`` handlers), because
            the hub serves these files in web pages
- ICON-004  a licence is declared
- ICON-005  ``source`` is a known value
- ICON-006  Font Awesome icons are CC-BY-4.0 and carry the attribution
- ICON-007  third-party brand icons (trademarks) are refused
- ICON-008  the icon is flagged provisional (warning only)
- ICON-009  the optional mono variant, when declared, passes 001-003
- ICON-010  third-party stock or brand art needs ``licence_confirmed =
            true`` (a purchased licence may not allow redistribution)
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ._record import (
    SOURCE_FONT_AWESOME_FREE,
    SOURCES,
    THIRD_PARTY_SOURCES,
    IconRecord,
)

_SVG_NS = "{http://www.w3.org/2000/svg}"
_RASTER_URI = re.compile(r"data:image/(?!svg\+xml)", re.IGNORECASE)
_FA_LICENCE = "CC-BY-4.0"
# Font Awesome's "brands" style is third-party logos and trademarks.
_BRAND_STYLES = frozenset({"brands", "brand"})


def _finding(level: str, code: str, message: str) -> dict:
    return {"level": level, "code": code, "message": message}


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def check_svg_file(path: Path | None, *, label: str = "icon") -> list:
    """Structural checks (ICON-001..003) on one SVG file."""
    if path is None or not Path(path).is_file():
        return [_finding("error", "ICON-001", f"{label} file not found: {path}")]
    try:
        root = ET.parse(str(path)).getroot()
    except ET.ParseError as exc:
        return [_finding("error", "ICON-001", f"{label} is not valid XML: {exc}")]
    if _local(root.tag) != "svg":
        return [
            _finding(
                "error",
                "ICON-001",
                f"{label} root element is <{_local(root.tag)}>, not <svg>",
            )
        ]
    findings = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag in ("image", "foreignObject"):
            findings.append(
                _finding(
                    "error",
                    "ICON-002",
                    f"{label} embeds <{tag}>; icons must be vector only",
                )
            )
        if tag == "script":
            findings.append(_finding("error", "ICON-003", f"{label} contains <script>"))
        for key, value in el.attrib.items():
            if _RASTER_URI.search(value):
                findings.append(
                    _finding("error", "ICON-002", f"{label} embeds a raster data: URI")
                )
            if _local(key).lower().startswith("on"):
                findings.append(
                    _finding(
                        "error",
                        "ICON-003",
                        f"{label} has an event handler attribute {_local(key)!r}",
                    )
                )
    return findings


def validate_record(record: IconRecord) -> list:
    """All checks for one ``IconRecord``; an empty list means valid."""
    findings = check_svg_file(record.path)
    if not record.licence.strip():
        findings.append(
            _finding("error", "ICON-004", "no licence declared in icon.toml")
        )
    if record.source not in SOURCES:
        findings.append(
            _finding(
                "error",
                "ICON-005",
                f"source {record.source!r} is not one of {sorted(SOURCES)}",
            )
        )
    if record.source == SOURCE_FONT_AWESOME_FREE:
        findings.extend(_check_font_awesome(record))
    if (record.style or "").lower() in _BRAND_STYLES:
        findings.append(
            _finding(
                "error",
                "ICON-007",
                "third-party brand icons (Font Awesome 'brands') are trademarks; "
                "use a generic or SciTeX icon instead",
            )
        )
    if record.source in THIRD_PARTY_SOURCES and not record.licence_confirmed:
        findings.append(
            _finding(
                "error",
                "ICON-010",
                f"source {record.source!r} is third-party art; set licence_confirmed = true only once the licence is confirmed to allow redistribution in packages and public repositories",
            )
        )
    if record.provisional:
        findings.append(
            _finding(
                "warning", "ICON-008", "icon is provisional (awaiting a final choice)"
            )
        )
    if record.mono_path is not None:
        for f in check_svg_file(record.mono_path, label="mono icon"):
            findings.append(dict(f, code="ICON-009"))
    return findings


def _check_font_awesome(record: IconRecord) -> list:
    findings = []
    if record.licence.strip() != _FA_LICENCE:
        findings.append(
            _finding(
                "error",
                "ICON-006",
                f"Font Awesome Free icons are {_FA_LICENCE}; licence is {record.licence!r}",
            )
        )
    attribution = record.attribution.lower()
    if "font awesome" not in attribution or "cc by 4.0" not in attribution:
        findings.append(
            _finding(
                "error",
                "ICON-006",
                "Font Awesome icons need an attribution naming 'Font Awesome' "
                "and 'CC BY 4.0'",
            )
        )
    if not record.source_version:
        findings.append(
            _finding(
                "error", "ICON-006", "Font Awesome icons must state source_version"
            )
        )
    return findings


def is_valid(findings: list) -> bool:
    """True when no finding has level ``error``."""
    return not any(f["level"] == "error" for f in findings)


# EOF
