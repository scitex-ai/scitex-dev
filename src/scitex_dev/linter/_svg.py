"""SVG linting: STX-IC001, vendored copies of registered package icons.

An ``.svg`` file is hashed and compared against the icon registry
(``scitex_dev.icons.registry_hashes``). A match is a finding unless the
file is the registered icon itself or lives in the owning package's own
project (nearest ``pyproject.toml`` names the same distribution).
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

try:  # Python >= 3.11
    import tomllib
except ImportError:  # pragma: no cover - 3.9/3.10 only
    import tomli as tomllib  # type: ignore[no-redef]


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@functools.lru_cache(maxsize=1)
def _installed_registry() -> dict:
    from ..icons import registry_hashes

    return registry_hashes()


def _owning_project(path: Path) -> str:
    """Distribution name from the nearest ``pyproject.toml`` above ``path``."""
    for parent in path.resolve().parents:
        candidate = parent / "pyproject.toml"
        if candidate.is_file():
            try:
                with open(candidate, "rb") as fh:
                    data = tomllib.load(fh)
            except (OSError, tomllib.TOMLDecodeError):
                return ""
            return _norm(str(data.get("project", {}).get("name", "")))
    return ""


def _is_owner_file(path: Path, record) -> bool:
    for own in (record.path, record.mono_path):
        if own is not None and Path(own).is_file():
            try:
                if path.resolve() == Path(own).resolve():
                    return True
            except OSError:
                continue
    return _owning_project(path) == _norm(record.package)


def lint_svg(path: Path, config=None, registry: dict | None = None) -> list:
    """Return STX-IC001 issues for ``path``.

    ``registry`` maps sha256 -> IconRecord; defaults to the installed
    registry (computed once per process).
    """
    from ..icons import sha256_file
    from ._emit import add_issue
    from ._rules._icon_copies import IC001
    from .config import load_config

    path = Path(path)
    if registry is None:
        registry = _installed_registry()
    if not registry:
        return []
    try:
        digest = sha256_file(path)
    except OSError:
        return []
    record = registry.get(digest)
    if record is None or _is_owner_file(path, record):
        return []
    if config is None:
        config = load_config(start_path=str(path))
    issues: list = []
    add_issue(
        issues,
        IC001,
        1,
        0,
        f"identical to {record.package}'s registered icon ({record.path.name})",
        config,
    )
    return issues


# EOF
