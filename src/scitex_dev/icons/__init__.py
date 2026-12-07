"""Package icon registry: one source of truth for SciTeX package icons.

Each leaf package ships its own icon as package data::

    src/<import_name>/_assets/icon.svg        # required, vector only
    src/<import_name>/_assets/icon-mono.svg   # optional single-colour variant
    src/<import_name>/_assets/icon.toml       # metadata, an [icon] table

``icon.toml``::

    [icon]
    file = "icon.svg"
    mono = "icon-mono.svg"            # optional
    licence = "CC-BY-4.0"             # SPDX id, or "LicenseRef-SciTeX"
    attribution = "Font Awesome Free 6.7.2 by Fonticons, Inc. (https://fontawesome.com), CC BY 4.0"
    source = "font-awesome-free"      # or "scitex" for SciTeX's own drawings
    source_version = "6.7.2"
    name = "file-pen"                 # upstream icon name
    style = "solid"
    provisional = false

This module finds those files in installed packages without importing
them, so every consumer (figrecipe icon packs, writer and live-paper, the
hub pages) reads the owner's file instead of keeping a copy. The linter
rule STX-IC001 flags copies by hash.

Public API::

    get(pkg) -> IconRecord            # "scitex-clew", "scitex_clew", "clew", or a path
    list_icons() -> list[IconRecord]  # every installed package with an icon
    validate(pkg) -> list[dict]       # findings; empty means valid
    catalog() -> dict                 # JSON-ready registry
    registry_hashes() -> dict         # sha256 -> package, for copy detection

Example::

    >>> from scitex_dev import icons
    >>> rec = icons.get("scitex-dev")          # doctest: +SKIP
    >>> rec.licence                             # doctest: +SKIP
    'CC-BY-4.0'
"""

from __future__ import annotations

from pathlib import Path

from ._discover import IconNotFoundError, iter_installed, resolve, sha256_file
from ._record import (
    ASSETS_DIR,
    METADATA_FILE,
    SOURCE_FONT_AWESOME_FREE,
    SOURCE_SCITEX,
    IconRecord,
)
from ._validate import is_valid, validate_record

CATALOG_SCHEMA = "scitex-dev.icons/1"

__all__ = [
    "ASSETS_DIR",
    "CATALOG_SCHEMA",
    "METADATA_FILE",
    "SOURCE_FONT_AWESOME_FREE",
    "SOURCE_SCITEX",
    "IconNotFoundError",
    "IconRecord",
    "catalog",
    "get",
    "is_valid",
    "list_icons",
    "registry_hashes",
    "sha256_file",
    "validate",
]


def get(pkg: str | Path) -> IconRecord:
    """Return the icon record of ``pkg``.

    ``pkg`` is a distribution name ("scitex-clew"), an import name
    ("scitex_clew"), a short SciTeX name ("clew"), or a path to a source
    checkout / package directory. Raises ``IconNotFoundError``.
    """
    return resolve(pkg)


def list_icons() -> list:
    """Icon records of every installed package that ships one, by package."""
    return sorted(iter_installed(), key=lambda r: r.package)


def validate(pkg: str | Path | IconRecord) -> list:
    """Validate a package's icon; returns findings (empty list = valid).

    A missing icon is itself a finding (ICON-000) rather than an exception,
    so a CI step can report it the same way as any other problem.
    """
    if isinstance(pkg, IconRecord):
        return validate_record(pkg)
    try:
        record = resolve(pkg)
    except (IconNotFoundError, ValueError, OSError) as exc:
        return [{"level": "error", "code": "ICON-000", "message": str(exc)}]
    return validate_record(record)


def catalog(*, with_findings: bool = False) -> dict:
    """JSON-ready registry of installed package icons."""
    entries = []
    for record in list_icons():
        entry = record.to_dict()
        if with_findings:
            findings = validate_record(record)
            entry["valid"] = is_valid(findings)
            entry["findings"] = findings
        entries.append(entry)
    return {"schema": CATALOG_SCHEMA, "count": len(entries), "icons": entries}


def registry_hashes() -> dict:
    """Map sha256 -> IconRecord for every registered icon file and mono variant."""
    hashes: dict = {}
    for record in list_icons():
        if record.sha256:
            hashes[record.sha256] = record
        if record.mono_sha256:
            hashes[record.mono_sha256] = record
    return hashes


# EOF
