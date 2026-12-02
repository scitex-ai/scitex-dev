"""Two installed distributions declaring one skill namespace never abort the plan."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from scitex_dev._cli.skills._manage._layout_install import _owners

OWNED = "scitex-audit-owned"
VENDOR = "scitex-audit-vendor"
ORPHAN = "scitex-audit-orphan"


def _dist(site: Path, name: str, entries: dict[str, str]) -> None:
    info = site / f"{name.replace('-', '_')}-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"
    )
    lines = "".join(f"{key} = {value}\n" for key, value in entries.items())
    (info / "entry_points.txt").write_text(f"[scitex_dev.skills]\n{lines}")


def _skills(site: Path, module: str, *namespaces: str) -> None:
    for namespace in namespaces:
        folder = site / module / "_skills" / namespace
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {namespace}\n---\n# {namespace}\n"
        )


@pytest.fixture
def site(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    _skills(site, "owned_mod", OWNED, ORPHAN)
    _skills(site, "vendor_mod", VENDOR, OWNED, ORPHAN)
    _dist(site, OWNED, {OWNED: "owned_mod", ORPHAN: "owned_mod"})
    _dist(
        site, VENDOR, {VENDOR: "vendor_mod", OWNED: "vendor_mod", ORPHAN: "vendor_mod"}
    )
    saved_path = sys.path[:]
    keys = {
        "SCITEX_DIR": str(tmp_path / "state"),
        "SCITEX_DEV_KNOB_STATE": str(tmp_path / "knobs.json"),
    }
    saved_env = {key: os.environ.get(key) for key in keys}
    sys.path.insert(0, str(site))
    os.environ.update(keys)
    yield site
    sys.path[:] = saved_path
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_shared_namespace_goes_to_same_named_distribution(site, tmp_path):
    # Arrange
    root = tmp_path / "skills"
    # Act
    owners, _, _ = _owners(None, "installed", root)
    # Assert
    assert (owners[OWNED], owners[VENDOR]) == ([OWNED], [VENDOR])


def test_shared_namespaces_are_reported_as_conflicts(site, tmp_path):
    # Arrange
    root = tmp_path / "skills"
    # Act
    _, _, conflicts = _owners(None, "installed", root)
    details = sorted(a.detail for a in conflicts if "scitex-audit" in a.detail)
    # Assert
    assert details == [
        f"namespace {ORPHAN!r} declared by {OWNED}, {VENDOR}; skipped by all",
        f"namespace {OWNED!r} declared by {OWNED}, {VENDOR}; installed from {OWNED}",
    ]


def test_package_filter_selects_vendor_without_vendored_namespace(site, tmp_path):
    # Arrange
    root = tmp_path / "skills"
    # Act
    owners, _, _ = _owners(VENDOR, "installed", root)
    # Assert
    assert owners == {VENDOR: [VENDOR]}
