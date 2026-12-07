"""Detect and refresh installed skill copies that lag their packages.

``scitex-dev dev skills install`` copies each package's skills into
``<scitex-dir>/skills/<pkg>/public/<skill>/`` and records, per skill, the
source directory in ``.scitex-skills.json``. Upgrading a package (``pip
install -U``) replaces its source but not the copy, so agents keep reading
the old skill. :func:`projection_status` compares every installed copy with
the skill files of the package installed in *this* environment;
:func:`sync_projections` reinstalls the stale ones through the normal layout
installer. Nothing outside the one-root layout is touched.
"""

from __future__ import annotations

import json
from pathlib import Path

MANIFEST = ".scitex-skills.json"


def _files(root: Path) -> dict[str, Path]:
    return {
        p.relative_to(root).as_posix(): p
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


def _same_tree(a: Path, b: Path) -> bool:
    fa, fb = _files(a), _files(b)
    return fa.keys() == fb.keys() and all(
        fa[k].read_bytes() == fb[k].read_bytes() for k in fa
    )


def _local_skill_dirs(owner: str) -> dict[str, Path]:
    """Skill name -> source directory in the package installed here."""
    from ...skill_registry import SkillRegistryError
    from .skills import list_skills

    try:
        listed = list_skills(package=owner)
    except SkillRegistryError:  # ambiguous or broken registry: judge nothing
        return {}
    dirs: dict[str, Path] = {}
    for name, entries in listed.items():
        for entry in entries:
            path, rel = entry.get("path", ""), entry.get("rel_path", "")
            if path and rel and path.endswith(rel):
                dirs[name] = Path(path[: -len(rel)]).resolve()
                break
    return dirs


def _version(owner: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(owner)
    except PackageNotFoundError:
        return None


def projection_status(
    package: str | None = None, *, root: Path | None = None
) -> list[dict]:
    """One record per installed public skill copy.

    ``status`` is ``current`` (copy equals this environment's package),
    ``stale`` (it differs), or ``not-installed-here`` (the owning package is
    not installed in this environment, so it cannot be judged from here).
    """
    from .layout import skills_root

    root = Path(root) if root is not None else skills_root()
    wanted = package.replace("_", "-").lower() if package else None
    records: list[dict] = []
    local_cache: dict[str, dict[str, Path]] = {}
    for manifest in sorted(root.glob(f"*/public/{MANIFEST}")):
        try:
            meta = json.loads(manifest.read_text())
        except (OSError, ValueError):
            continue
        for skill in meta.get("skills", []):
            owner = str(skill.get("owner") or manifest.parent.parent.name)
            if wanted and owner.replace("_", "-").lower() != wanted:
                continue
            name = str(skill.get("name"))
            installed = manifest.parent / name
            if owner not in local_cache:
                local_cache[owner] = _local_skill_dirs(owner)
            local = local_cache[owner].get(name)
            if local is None or not installed.is_dir():
                status = "not-installed-here"
            else:
                status = "current" if _same_tree(local, installed) else "stale"
            records.append(
                {
                    "owner": owner,
                    "skill": name,
                    "status": status,
                    "installed_copy": str(installed),
                    "recorded_source": skill.get("source"),
                    "local_source": str(local) if local else None,
                    "package_version": _version(owner),
                }
            )
    return records


def sync_projections(
    package: str | None = None,
    *,
    dry_run: bool = False,
    root: Path | None = None,
) -> list[dict]:
    """Reinstall every stale copy from this environment; return the status records.

    Each stale owner is reinstalled once with the layout installer (the code
    path of ``scitex-dev dev skills install --package <owner>``); records get
    ``action`` = ``refreshed`` / ``would-refresh`` / ``failed`` / ``none``.
    """
    import contextlib
    import io

    from ..._cli.skills._manage._layout_install import run_layout_install

    records = projection_status(package, root=root)
    stale_owners = sorted({r["owner"] for r in records if r["status"] == "stale"})
    outcome: dict[str, str] = {}
    for owner in stale_owners:
        if dry_run:
            outcome[owner] = "would-refresh"
            continue
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_layout_install(
                package=owner,
                source="installed",
                clean=False,
                link=False,
                no_link=False,
                dry_run=False,
                as_json=False,
                harness_links=True,
            )
        outcome[owner] = "refreshed" if code == 0 else "failed"
    for record in records:
        record["action"] = (
            outcome.get(record["owner"], "none")
            if record["status"] == "stale"
            else "none"
        )
    return records


__all__ = ["projection_status", "sync_projections"]
