#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for _discovery module."""

import json
import sys
from dataclasses import dataclass

import pytest

from scitex_dev._core.discovery import (
    discover_packages,
    get_package_root,
    get_sphinx_source,
    invalidate_cache,
)


@dataclass
class _FakeEP:
    """Tiny stand-in for ``importlib.metadata.EntryPoint``."""

    name: str
    value: str


@pytest.fixture(autouse=True)
def clear_cache():
    """Ensure discovery cache is cleared between tests."""
    invalidate_cache()
    yield
    invalidate_cache()


@pytest.fixture
def editable_install(tmp_path):
    """Write the files that ``pip install -e`` leaves, without the import hook."""
    site = tmp_path / "site"
    info = site / "editable_probe_pkg-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: editable-probe-pkg\nVersion: 1.0\n"
    )

    def install(folder):
        project = tmp_path / folder
        source = project / "src" / "editable_probe_pkg"
        source.mkdir(parents=True)
        (info / "direct_url.json").write_text(
            json.dumps({"url": project.as_uri(), "dir_info": {"editable": True}})
        )
        return source

    sys.path.insert(0, str(site))
    yield install
    sys.path.remove(str(site))


class TestDiscoverPackages:
    def test_discover_packages_returns_dict_mapping(self):
        # Arrange
        # Act
        # Assert
        result = discover_packages()
        assert isinstance(result, dict)

    def test_repeated_calls_return_cached_object(self):
        """Second call should return cached result."""
        # Arrange
        # Act
        # Assert
        result1 = discover_packages()
        result2 = discover_packages()
        assert result1 is result2  # Same object (cached)

    def test_invalidate_cache_forces_fresh_discovery(self):
        # Arrange
        # Act
        # Assert
        result1 = discover_packages()
        invalidate_cache()
        result2 = discover_packages()
        assert result1 is not result2  # Different objects

    def test_with_injected_entry_points(self):
        """Injected entry_points_fn + empty ecosystem yields just the EP entries."""
        # Arrange
        # Act
        # Assert
        eps = [_FakeEP(name="test-pkg", value="test_pkg")]
        result = discover_packages(
            entry_points_fn=lambda group: eps,
            ecosystem={},
        )
        assert result == {"test-pkg": "test_pkg"}

    def test_handles_entry_point_error(self):
        """Should return empty dict on error, not raise."""

        # Arrange
        # Act
        # Assert
        def _raises(group):
            raise RuntimeError("simulated entry-points failure")

        result = discover_packages(entry_points_fn=_raises, ecosystem={})
        assert result == {}


class TestGetPackageRoot:
    def test_existing_package_returns_path(self):
        # os is always available
        # Arrange
        # Act
        # Assert
        root = get_package_root("os")
        assert root is not None

    def test_nonexistent_package_returns_none(self):
        # Arrange
        # Act
        # Assert
        result = get_package_root("nonexistent_package_xyz_123")
        assert result is None

    def test_package_with_path(self):
        # Arrange
        # Act
        # Assert
        root = get_package_root("json")
        assert root is not None

    @pytest.mark.parametrize("folder", ["plain", "with space", "caf\u00e9 100%25"])
    def test_editable_source_is_found_whatever_its_path(self, editable_install, folder):
        # Arrange
        source = editable_install(folder)
        # Act
        root = get_package_root("editable_probe_pkg")
        # Assert
        assert root == source


class TestGetSphinxSource:
    def test_nonexistent_package_returns_none(self):
        # Arrange
        # Act
        # Assert
        result = get_sphinx_source("nonexistent_package_xyz_123")
        assert result is None

    def test_package_without_sphinx(self):
        # os module won't have sphinx docs
        # Arrange
        # Act
        # Assert
        result = get_sphinx_source("os")
        assert result is None
