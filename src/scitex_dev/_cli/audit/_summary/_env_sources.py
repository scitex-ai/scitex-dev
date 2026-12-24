"""Which files §6a reads when it checks environment-variable names.

The rule used to take its list from the installed distribution. An editable
install records no ``.py`` file there, so in CI, where every package is
installed that way, the rule passed without reading anything.
"""

from __future__ import annotations

import importlib.metadata as im
from pathlib import Path

__all__ = ["env_scan_files"]


def _is_package_source(relative: str) -> bool:
    """True for a ``.py`` file that is not a test."""
    parts = Path(relative).parts
    return (
        relative.endswith(".py")
        and "tests" not in parts
        and not any(part.startswith("test_") for part in parts)
    )


def _in_tree(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.py")
        if _is_package_source(str(path.relative_to(root)))
    )


def _in_distribution(package: str) -> list[Path]:
    try:
        files = im.distribution(package).files or []
    except im.PackageNotFoundError:
        return []
    return [Path(f.locate()) for f in files if _is_package_source(str(f))]


def env_scan_files(package: str, repo_root: Path | None = None) -> list[Path]:
    """The package's own source files, from the first place that has any.

    The audited checkout comes first, because it is what the audit is about.
    Then the files the installed distribution lists, then the directory the
    package is imported from.
    """
    if repo_root is not None:
        name = package.replace("-", "_")
        for tree in (Path(repo_root) / "src" / name, Path(repo_root) / name):
            files = _in_tree(tree) if tree.is_dir() else []
            if files:
                return files
    files = _in_distribution(package)
    if files:
        return files
    from ._audit import _resolve_pkg_root

    root = _resolve_pkg_root(package)
    return _in_tree(root) if root is not None and root.is_dir() else []
