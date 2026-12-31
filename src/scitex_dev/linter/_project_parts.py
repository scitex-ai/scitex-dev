"""The folders of a file, counted from its project and not from the disk."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=4096)
def _root_of(folder: Path) -> Path | None:
    for marker in (".git", "pyproject.toml"):
        for candidate in (folder, *folder.parents):
            if (candidate / marker).exists():
                return candidate
    return None


def project_parts(filepath: str | Path) -> tuple[str, ...]:
    """The parts of ``filepath`` below its project folder.

    A checkout below ``/data/src`` or ``/data/test`` is not a library or a
    test for that reason. Without a project folder all parts count.
    """
    path = Path(filepath)
    if not path.is_absolute():
        path = Path.cwd() / path
    root = _root_of(path.parent)
    return path.relative_to(root).parts if root else Path(filepath).parts


# EOF
