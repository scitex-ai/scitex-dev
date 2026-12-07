"""Find package icons without importing the packages.

A leaf package declares its icon with two package-data files::

    src/<import_name>/_assets/icon.svg    # the icon (vector only)
    src/<import_name>/_assets/icon.toml   # licence, attribution, source

The metadata lives beside the icon, not in ``pyproject.toml``, because a
wheel does not ship ``pyproject.toml``: installed consumers (the hub, a
live-paper bundle, figrecipe) could not read it. ``icon.toml`` uses the
same keys a ``[tool.scitex.icon]`` table would, under an ``[icon]`` table.

Discovery uses ``importlib.util.find_spec`` on top-level names only, which
locates a package directory without executing its ``__init__``. A
consumer that must not import a package (live-paper and clew) can still
read that package's icon this way.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
from collections.abc import Iterator
from pathlib import Path

from ._record import (
    ASSETS_DIR,
    DEFAULT_ICON_FILE,
    METADATA_FILE,
    IconRecord,
)

try:  # Python >= 3.11
    import tomllib
except ImportError:  # pragma: no cover - exercised on 3.9/3.10 only
    import tomli as tomllib  # type: ignore[no-redef]

_KNOWN_KEYS = {
    "file",
    "mono",
    "licence",
    "license",
    "attribution",
    "source",
    "source_version",
    "name",
    "style",
    "provisional",
    "licence_confirmed",
}


class IconNotFoundError(LookupError):
    """The package is not installed or does not ship an icon."""


def sha256_file(path: str | Path) -> str:
    """Hex SHA-256 of a file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name.strip()).lower()


def _package_dir(import_name: str) -> Path | None:
    """Directory of a top-level package, located without importing it."""
    if not import_name.isidentifier():
        return None
    try:
        spec = importlib.util.find_spec(import_name)
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    for location in spec.submodule_search_locations:
        if (Path(location) / ASSETS_DIR / METADATA_FILE).is_file():
            return Path(location)
    return Path(next(iter(spec.submodule_search_locations)))


def _distribution_of(import_name: str) -> tuple[str, str | None]:
    """(distribution name, version) for a top-level import name."""
    from importlib import metadata

    guess = import_name.replace("_", "-")
    try:
        return guess, metadata.version(guess)
    except metadata.PackageNotFoundError:
        pass
    return _installed_index().get(import_name, (guess, None))


def _installed_index() -> dict:
    """Map top-level import name -> (distribution name, version).

    Reads each distribution's ``top_level.txt`` (cheap) and falls back to
    the normalised distribution name, which also covers editable installs.
    ``importlib.metadata.packages_distributions`` is avoided: it parses
    every RECORD file and costs about a second on a full environment.
    """
    from importlib import metadata

    index: dict = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name") or ""
        if not name:
            continue
        entry = (name, dist.version)
        top_level = dist.read_text("top_level.txt") or ""
        for line in top_level.split():
            index.setdefault(line.strip(), entry)
        index.setdefault(_normalize(name), entry)
    return index


def candidate_import_names(pkg: str) -> list:
    """Import names to try for ``pkg`` ("scitex-clew", "scitex_clew", "clew")."""
    base = _normalize(pkg)
    names = [base]
    if not base.startswith("scitex_"):
        names.append(f"scitex_{base}")
    return names


def load_metadata(assets_dir: Path) -> dict:
    """Parse ``<assets_dir>/icon.toml`` and return its ``[icon]`` table."""
    meta_path = assets_dir / METADATA_FILE
    with open(meta_path, "rb") as fh:
        data = tomllib.load(fh)
    table = data.get("icon")
    if not isinstance(table, dict):
        raise TypeError(f"{meta_path}: missing [icon] table")
    return table


def record_from_dir(
    pkg_dir: Path,
    *,
    import_name: str | None = None,
    package: str | None = None,
    version: str | None = None,
) -> IconRecord:
    """Build an ``IconRecord`` from a package directory holding ``_assets/``."""
    pkg_dir = Path(pkg_dir)
    assets = pkg_dir / ASSETS_DIR
    if not (assets / METADATA_FILE).is_file():
        raise IconNotFoundError(f"{pkg_dir}: no {ASSETS_DIR}/{METADATA_FILE}")
    meta = load_metadata(assets)
    import_name = import_name or pkg_dir.name
    if package is None:
        package, version = _distribution_of(import_name)
    icon_path = assets / str(meta.get("file", DEFAULT_ICON_FILE))
    mono_path = assets / str(meta["mono"]) if meta.get("mono") else None
    return IconRecord(
        package=package,
        import_name=import_name,
        version=version,
        path=icon_path,
        sha256=sha256_file(icon_path) if icon_path.is_file() else "",
        licence=str(meta.get("licence", meta.get("license", ""))),
        attribution=str(meta.get("attribution", "")),
        source=str(meta.get("source", "")),
        source_version=_opt_str(meta.get("source_version")),
        name=_opt_str(meta.get("name")),
        style=_opt_str(meta.get("style")),
        mono_path=mono_path,
        mono_sha256=(
            sha256_file(mono_path) if mono_path and mono_path.is_file() else None
        ),
        provisional=bool(meta.get("provisional", False)),
        licence_confirmed=meta.get("licence_confirmed") is True,
        extra={k: v for k, v in meta.items() if k not in _KNOWN_KEYS},
    )


def _opt_str(value) -> str | None:
    return None if value in (None, "") else str(value)


def find_package_dir_in_checkout(root: Path) -> Path | None:
    """Package directory with ``_assets/icon.toml`` in a source checkout."""
    root = Path(root)
    if (root / ASSETS_DIR / METADATA_FILE).is_file():
        return root
    for parent in (root / "src", root):
        if not parent.is_dir():
            continue
        for child in sorted(parent.iterdir()):
            if (child / ASSETS_DIR / METADATA_FILE).is_file():
                return child
    return None


def resolve(pkg: str | Path) -> IconRecord:
    """Return the icon record for an installed package name or a local path."""
    as_path = Path(pkg)
    if isinstance(pkg, Path) or ("/" in str(pkg) and as_path.exists()):
        pkg_dir = find_package_dir_in_checkout(as_path)
        if pkg_dir is None:
            raise IconNotFoundError(
                f"{pkg}: no package with {ASSETS_DIR}/{METADATA_FILE}"
            )
        return record_from_dir(pkg_dir)
    for import_name in candidate_import_names(str(pkg)):
        pkg_dir = _package_dir(import_name)
        if pkg_dir is not None and (pkg_dir / ASSETS_DIR / METADATA_FILE).is_file():
            return record_from_dir(pkg_dir, import_name=import_name)
    raise IconNotFoundError(
        f"No icon for {pkg!r}: package not installed, or it ships no "
        f"{ASSETS_DIR}/{METADATA_FILE}"
    )


def iter_installed() -> Iterator[IconRecord]:
    """Yield the icon record of every installed package that ships one."""
    seen_dirs: set = set()
    index = _installed_index()
    for import_name in sorted(index):
        if import_name.startswith("_"):
            continue
        pkg_dir = _package_dir(import_name)
        if pkg_dir is None or not (pkg_dir / ASSETS_DIR / METADATA_FILE).is_file():
            continue
        key = pkg_dir.resolve()
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
        package, version = index[import_name]
        try:
            yield record_from_dir(
                pkg_dir, import_name=import_name, package=package, version=version
            )
        except (OSError, ValueError, tomllib.TOMLDecodeError):
            continue


# EOF
