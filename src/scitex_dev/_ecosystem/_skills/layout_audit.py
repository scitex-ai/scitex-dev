"""Placement audit for the one-root skill layout.

Rules (documented in ``general/03_interface/04_skills/06_public-vs-private.md``):

* ``SL-001`` — a ``SKILL.md`` lies outside ``skills/<pkg>/{public,private}/<skill>/``.
* ``SL-002`` — a private (``*-private``) or personal skill sits on a ``public/`` side.

The scan root is a SciTeX directory (``~/.scitex`` by default, or a tracked
copy such as a dotfiles ``src/.scitex``). ``allow`` lists extra paths, relative
to the scan root or absolute, whose ``SKILL.md`` files are accepted as is.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ...skill_registry import MANIFEST_NAME
from .layout import PUBLIC, SIDES

#: Personal-skill namespace prefixes flagged on a public side by default.
DEFAULT_PERSONAL = ("ywatanabe",)
_PRUNE = {".git", "__pycache__", "node_modules", ".venv"}


@dataclass(frozen=True)
class LayoutFinding:
    code: str
    path: Path
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "path": str(self.path), "message": self.message}


def _allowed(path: Path, allowed: list[Path]) -> bool:
    for base in allowed:
        try:
            path.relative_to(base)
            return True
        except ValueError:
            continue
    return False


def _is_personal(pkg: str, skill: str, personal: Iterable[str]) -> bool:
    return any(
        pkg == name or skill == name or skill.startswith(f"{name}-")
        for name in personal
    )


def audit_layout(
    scan_root: Path,
    *,
    allow: Iterable[str | Path] = (),
    personal: Iterable[str] = DEFAULT_PERSONAL,
) -> list[LayoutFinding]:
    """Return placement findings for every skill under ``scan_root``."""
    scan_root = Path(scan_root)
    skills = scan_root / "skills"
    allowed = [
        Path(item) if Path(item).is_absolute() else scan_root / item for item in allow
    ]
    personal = tuple(personal)
    findings: list[LayoutFinding] = []
    for directory, dirs, files in os.walk(scan_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _PRUNE)
        if "SKILL.md" not in files:
            continue
        skill_md = Path(directory) / "SKILL.md"
        if _allowed(skill_md, allowed):
            continue
        try:
            parts = skill_md.relative_to(skills).parts
        except ValueError:
            parts = ()
        in_skill_dir = len(parts) >= 4 and parts[1] in SIDES
        generated_index = (
            len(parts) == 3
            and parts[1] == PUBLIC
            and (skills / parts[0] / PUBLIC / MANIFEST_NAME).is_file()
        )
        if not (in_skill_dir or generated_index):
            findings.append(
                LayoutFinding(
                    "SL-001",
                    skill_md,
                    "SKILL.md outside skills/<pkg>/{public,private}/<skill>/",
                )
            )
    if skills.is_dir():
        for pkg_dir in sorted(p for p in skills.iterdir() if p.is_dir()):
            public = pkg_dir / PUBLIC
            if not public.is_dir():
                continue
            for skill_dir in sorted(p for p in public.iterdir() if p.is_dir()):
                name = skill_dir.name
                if name.endswith("-private") or _is_personal(
                    pkg_dir.name, name, personal
                ):
                    findings.append(
                        LayoutFinding(
                            "SL-002",
                            skill_dir,
                            "private or personal skill on a public side; "
                            f"move it to {pkg_dir.name}/private/{name}/",
                        )
                    )
    return findings


__all__ = ["DEFAULT_PERSONAL", "LayoutFinding", "audit_layout"]
