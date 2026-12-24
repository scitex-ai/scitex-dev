"""Detect and refresh shown skill copies that lag their installed packages.

``scitex-dev dev skills install`` copies each package's skills into
``<scitex-dir>/skills/<pkg>/public/<skill>/`` and links them for the agents.
Upgrading a package replaces its source but not the copy, so agents keep
reading the old pages. :func:`check_projections` compares every copy and link
with the packages installed in *this* environment; :func:`sync_projections`
installs what differs through the normal layout installer and writes nothing
when nothing differs.

Pages and links that the installer did not write are never changed: the
installer refuses a package whose shown pages were edited by hand, and the
report names the page.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

MANIFEST = ".scitex-skills.json"
#: Files the installer itself keeps next to the skills of a package.
_INSTALLER_FILES = {MANIFEST, "SKILL.md"}
#: Installer findings that mean "a person changed this", in plain words.
_BY_HAND = {
    "SP-402": "edited by hand",
    "SP-301": "put there by hand",
    "SI-200": "folder not written by the installer",
    "SI-203": "edited by hand",
}


@dataclass(frozen=True)
class SkillsReport:
    """What the agents are shown, compared with the installed packages."""

    #: One dict per skill; see :func:`projection_status`.
    records: list[dict]
    #: Skills that two packages bring, and packages whose skills cannot be
    #: read. ``resolved`` is true when the skill has one named owner.
    conflicts: list[dict]
    #: Agent links that are missing or outdated.
    links: list[dict]
    #: Pages and links of a person, left as they are.
    kept: list[str]

    @property
    def outdated(self) -> list[dict]:
        return [r for r in self.records if r["status"] in ("stale", "missing")]

    @property
    def unresolved(self) -> list[dict]:
        return [c for c in self.conflicts if not c["resolved"]]

    @property
    def failed(self) -> list[dict]:
        return [r for r in self.records + self.links if r.get("action") == "failed"]

    @property
    def current(self) -> bool:
        return not (self.outdated or self.links or self.unresolved)


def _pages(root: Path) -> dict[str, bytes]:
    """Relative path -> content without the export stamps, for one skill."""
    from .legacy_export import exported_page
    from .skills import skill_files

    pages: dict[str, bytes] = {}
    for path in skill_files(root):
        rel, data = path.relative_to(root).as_posix(), path.read_bytes()
        if path.suffix == ".md":
            with contextlib.suppress(UnicodeDecodeError):
                text = data.decode("utf-8").replace("\r\n", "\n")
                data = exported_page(text, rel, version="", source="").encode("utf-8")
        pages[rel] = data
    return pages


def _different_pages(source: Path, shown: Path) -> list[str]:
    if source.resolve() == shown.resolve():
        return []  # live link to the package itself
    a, b = _pages(source), _pages(shown)
    return sorted(rel for rel in a.keys() | b.keys() if a.get(rel) != b.get(rel))


def _shown_version(skill_md: Path) -> str | None:
    """The version stamp of a shown copy; None when it carries none."""
    try:
        text = skill_md.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    header = re.match(r"---[ \t]*\n(.*?)^---", text, re.DOTALL | re.MULTILINE)
    if header is None:
        return None
    stamp = re.search(r"^version:[ \t]*(\S+)", header[1], re.MULTILINE)
    return stamp[1].strip("'\"") if stamp else None


def _local_skill_dirs(owner: str, discover=None) -> dict[str, Path]:
    """Skill name -> source directory in the package installed here."""
    from ...skill_registry import SkillRegistryError
    from .skills import list_skills

    try:
        listed = list_skills(package=owner, _discover_fn=discover)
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


def _shown_skills(root: Path) -> tuple[dict[tuple[str, str], dict], list[Path]]:
    """What the installer recorded under ``root``, and entries it did not write."""
    from ..._core.names import normalize_distribution_name

    shown: dict[tuple[str, str], dict] = {}
    foreign: list[Path] = []
    for public in sorted(root.glob("*/public")):
        try:
            skills = json.loads((public / MANIFEST).read_text()).get("skills", [])
        except (OSError, ValueError):
            skills = []
        for skill in skills:
            owner = str(skill.get("owner") or public.parent.name)
            shown[normalize_distribution_name(owner), str(skill.get("name"))] = {
                "copy": public / str(skill.get("name")),
                "source": skill.get("source"),
            }
        ours = {str(skill.get("name")) for skill in skills} | _INSTALLER_FILES
        foreign += [p for p in sorted(public.iterdir()) if p.name not in ours]
    return shown, foreign


def _status(source: Path | None, copy: Path, pages: list[str], owner: str, dropped):
    if source is not None:
        if not copy.is_dir():
            return "missing"
        return "stale" if pages else "current"
    if dropped:
        return "stale"
    return "not-installed-here" if _version(owner) is None else "not-judged"


def _inspect(package: str | None, root: Path) -> SkillsReport:
    from ..._cli.skills._manage._layout_install import _owners
    from ..._core.names import normalize_distribution_name
    from .layout import PUBLIC, short_name

    wanted = normalize_distribution_name(package) if package else None
    owners, discovery, claims = _owners(None, "installed", root)
    local = {
        (owner, name): path
        for owner in owners
        for name, path in _local_skill_dirs(owner, discovery[owner]).items()
    }
    provided = {name for _, name in local}
    claimed = {action.path.name for action in claims}
    shown, foreign = _shown_skills(root)
    records: list[dict] = []
    for owner, name in sorted(local.keys() | shown.keys()):
        if wanted not in (None, owner):
            continue
        source = local.get((owner, name))
        seen = shown.get((owner, name))
        copy = seen["copy"] if seen else root / short_name(owner) / PUBLIC / name
        pages = _different_pages(source, copy) if source and copy.is_dir() else []
        # The installed package no longer brings this skill, or another package
        # is its owner now. An unresolved claim is a conflict, not a removal.
        dropped = owner in owners and (name not in claimed or name in provided)
        records.append(
            {
                "owner": owner,
                "skill": name,
                "status": _status(source, copy, pages, owner, dropped),
                "pages": pages,
                "installed_copy": str(copy),
                "recorded_source": seen["source"] if seen else None,
                "local_source": str(source) if source else None,
                "package_version": _version(owner),
                "shown_version": _shown_version(copy / "SKILL.md"),
            }
        )
    conflicts = [
        {
            "path": str(action.path),
            "detail": action.detail,
            "resolved": action.path.name in provided,
        }
        for action in claims
        if wanted is None
        or re.search(rf"(?<![\w-]){re.escape(wanted)}(?![\w-])", action.detail)
    ]
    kept = [
        f"{path}: put there by hand"
        for path in foreign
        if wanted is None or path.parent.parent.name == short_name(wanted)
    ]
    return SkillsReport(records, conflicts, [], kept)


def projection_status(
    package: str | None = None, *, root: Path | None = None
) -> list[dict]:
    """One record per public skill that is shown or installed.

    ``status`` is ``current`` (same content as this environment's package, the
    version stamps aside), ``stale`` (it differs; ``pages`` names the files, or
    is empty when the package no longer brings the skill), ``missing``
    (installed here, not shown yet), ``not-installed-here`` (the owning package
    is not installed in this environment) or ``not-judged`` (it is installed
    but disabled, in conflict, or unreadable).
    """
    from .layout import skills_root

    return _inspect(package, Path(root) if root else skills_root()).records


def _with_links(report: SkillsReport, package: str | None):
    """Add the agent links: what to write, what clashes, what a person placed."""
    from .layout import plan_harness_links, skills_root

    names = {record["skill"] for record in report.records}
    pending, clashes, kept = [], {}, []
    for action in plan_harness_links(skills_root(), Path.home()):
        if package is not None and action.path.name not in names:
            continue
        if action.kind == "conflict" and action.target is None:
            clashes[action.path.name] = action  # one name in two packages
        elif action.kind == "conflict":
            kept.append(f"{action.path}: {action.detail}")
        elif action.kind != "ok":
            pending.append(action)
    conflicts = report.conflicts + [
        {
            "path": str(action.path),
            "detail": f"{name!r}: {action.detail}",
            "resolved": False,
        }
        for name, action in clashes.items()
    ]
    links = [{**action.to_dict(), "action": "none"} for action in pending]
    return (
        replace(report, conflicts=conflicts, links=links, kept=report.kept + kept),
        pending,
    )


def check_projections(package: str | None = None) -> SkillsReport:
    """Compare the shown skills and links with the installed packages; read only."""
    from .layout import skills_root

    report, _ = _with_links(_inspect(package, skills_root()), package)
    for record in report.records:
        record["action"] = "none"
    return report


def _install(owner: str) -> str | None:
    """Install one package's skills; return why it was refused, or None."""
    import click

    from ..._cli.skills._manage._layout_install import run_layout_install
    from ...skill_registry import SkillRegistryError

    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = run_layout_install(
                package=owner,
                source="installed",
                clean=False,
                link=False,
                no_link=False,
                dry_run=False,
                as_json=True,
                harness_links=False,
            )
    except click.ClickException as error:
        return error.format_message()
    except (SkillRegistryError, OSError, ValueError) as error:
        return str(error) or type(error).__name__
    if code == 0:
        return None
    findings = [
        finding
        for info in json.loads(out.getvalue())["packages"].values()
        for finding in info.get("findings", ())
    ]
    return "; ".join(
        f"{f['path']}: {_BY_HAND.get(f['code'], f['message'])}" for f in findings
    )


def sync_projections(
    package: str | None = None, *, dry_run: bool = False
) -> SkillsReport:
    """Install every outdated or missing skill copy, then repair the agent links.

    Each owner is installed once with the layout installer (the code path of
    ``scitex-dev dev skills install --package <owner>``). A refused owner does
    not stop the others. Records and links get ``action`` = ``refreshed`` /
    ``would-refresh`` / ``failed`` / ``none``; a failed one says why in
    ``detail``.
    """
    from .layout import apply, skills_root

    report = _inspect(package, skills_root())
    for record in report.records:
        record["action"] = "none"
    refused: dict[str, str | None] = {}
    for record in report.outdated:
        owner = record["owner"]
        if dry_run:
            record["action"] = "would-refresh"
            continue
        if owner not in refused:
            refused[owner] = _install(owner)
        record["action"] = "refreshed" if refused[owner] is None else "failed"
        if refused[owner] is not None:
            record["detail"] = refused[owner]
    report, pending = _with_links(report, package)
    for link, action in zip(report.links, pending):
        if dry_run:
            link["action"] = "would-refresh"
            continue
        try:
            apply([action])
            link["action"] = "refreshed"
        except OSError as error:
            link.update(action="failed", detail=str(error))
    return report


__all__ = [
    "SkillsReport",
    "check_projections",
    "projection_status",
    "sync_projections",
]
