#!/usr/bin/env python3
"""Default ``skills install``: build ``~/.scitex/skills/<pkg>/{public,private}/``.

1. Install each owning package's public skills into ``<pkg>/public/``.
2. Report private skills already present under ``<pkg>/private/``.
3. Link every skill into the hub ``~/.agents/skills/`` (Codex reads it), link
   ``~/.claude/skills/<skill>`` to the hub entry, and drop the duplicate
   ``~/.codex/skills/`` links an older version wrote.
4. Turn a managed pre-layout store ``~/.scitex/dev/skills/`` into a
   deprecation shim of symlinks (kept for one release).
"""

from __future__ import annotations

import json
from pathlib import Path

import click

from ...._core.names import normalize_distribution_name
from ...._ecosystem._skills.layout import (
    PUBLIC,
    LayoutAction,
    SkillEntry,
    apply,
    plan_harness_links,
    plan_legacy_shim,
    plan_private,
    scitex_dir,
    short_name,
    skills_root,
)
from ....skill_registry import MANIFEST_NAME, SCHEMA, SkillRegistryError
from ._helpers import _require_untracked_destination
from ._projection_finalize import install_result_dict

LAYOUT_SCHEMA = "scitex-skills-layout/1"


def _claims(root: Path):
    """Assign each declared namespace to one distribution.

    A namespace declared by several distributions (e.g. one package vendoring
    another's skills) goes to the distribution of the same name; the others
    skip it. Without such an owner the namespace is skipped by all of them.
    Before that a retired package gives way to its successor, as in
    ``discover_skill_packages``; it stays in ``keep`` with nothing left.
    Either way the collision is reported as a conflict, never fatal.
    """
    from ...._ecosystem._core import without_retired
    from ...._core.provider_metadata import read_provider_metadata
    from ...._ecosystem._skills.installed_providers import _enabled_state

    enabled = _enabled_state()
    declared: dict[str, set[str]] = {}
    for item in read_provider_metadata("scitex_dev.skills"):
        if enabled.get(item.distribution, True):
            declared.setdefault(item.name, set()).add(item.distribution)
    keep: dict[str, set[str]] = {}
    conflicts: list[LayoutAction] = []
    for name, dists in sorted(declared.items()):
        living = without_retired(dists)
        for retired in dists - living:
            keep.setdefault(retired, set())
        if len(living) == 1:
            (owner,) = living
        else:
            owner = name if name in living else None
        if owner is not None:
            keep.setdefault(owner, set()).add(name)
        if len(dists) > 1:
            detail = f"namespace {name!r} declared by {', '.join(sorted(dists))}; " + (
                f"installed from {owner}" if owner else "skipped by all"
            )
            conflicts.append(
                (dists, LayoutAction("conflict", root / "*" / PUBLIC / name, None, detail))
            )
    return keep, conflicts, frozenset(declared)


def _scoped_discovery(owner: str, names: set[str], excluded: frozenset[str]):
    """Discovery limited to one distribution and the namespaces it keeps."""
    from ...._ecosystem._skills.installed_providers import (
        SkillPackages,
        discover_skill_packages,
    )

    def discover():
        found = discover_skill_packages(owner=owner)
        result = SkillPackages()
        result.excluded = excluded
        for name in sorted(names & set(found)):
            result[name] = found[name]
            result.owners[name] = owner
        return result

    return discover


def _owners(package, source, root):
    """Return ({owner: namespaces}, {owner: discover_fn}, conflict actions)."""
    if source == "pypi":
        if package is None:
            raise click.UsageError(
                "--source pypi needs --package (or an explicit --directory)"
            )
        return {normalize_distribution_name(package): []}, {}, []
    from ...._ecosystem._skills.skills import list_skills

    keep, claim_conflicts, declared = _claims(root)
    wanted = normalize_distribution_name(package) if package else None
    conflicts = [
        action
        for dists, action in claim_conflicts
        if wanted is None or wanted in dists
    ]
    owners: dict[str, list[str]] = {}
    discovery = {}
    for owner, names in sorted(keep.items()):
        if wanted is not None and wanted != owner and wanted not in names:
            continue
        discover = _scoped_discovery(owner, names, declared - names)
        try:
            listed = list_skills(package=owner, _discover_fn=discover)
        except SkillRegistryError as error:
            conflicts.append(
                LayoutAction("conflict", root / short_name(owner), None, str(error))
            )
            continue
        # Nothing left, but shown pages of before: they have to go.
        if listed or (root / short_name(owner) / PUBLIC / MANIFEST_NAME).is_file():
            owners[owner] = sorted(listed)
            discovery[owner] = discover
    if wanted is not None and not owners:
        raise click.ClickException(f"no installed skill provider named {package!r}")
    return owners, discovery, conflicts


def _echo_actions(actions: list[LayoutAction], dry_run: bool) -> None:
    verb = "would " if dry_run else ""
    for action in actions:
        if action.kind == "ok":
            continue
        arrow = f" -> {action.target}" if action.target is not None else ""
        note = f"  ({action.detail})" if action.detail else ""
        line = f"  {verb}{action.kind}: {action.path}{arrow}{note}"
        click.echo(line, err=action.kind == "conflict")


def run_layout_install(
    *,
    package,
    source,
    clean,
    link,
    no_link,
    dry_run,
    as_json,
    harness_links=True,
    home: Path | None = None,
):
    """Run the default layout install; return the process exit code."""
    from ...._ecosystem._skills.transaction import install_projection

    base = scitex_dir()
    root = skills_root(base)
    home = home if home is not None else Path.home()
    owners, discovery, claim_conflicts = _owners(package, source, root)
    targets = {owner: root / short_name(owner) / PUBLIC for owner in owners}
    for target in targets.values():
        _require_untracked_destination(target)
    planned = [
        SkillEntry(short_name(owner), PUBLIC, ns, targets[owner] / ns)
        for owner, namespaces in owners.items()
        for ns in namespaces
    ]

    packages: dict[str, dict] = {}
    ok = True
    for owner, target in sorted(targets.items()):
        if dry_run:
            packages[owner] = {"destination": str(target), "skills": owners[owner]}
            continue
        finalized, exported = install_projection(
            target,
            package=owner if owners[owner] or source == "pypi" else None,
            clean=clean,
            source=source,
            link=link,
            force_copy=no_link,
            _discover_fn=discovery.get(owner),
        )
        packages[owner] = install_result_dict(finalized, exported, target)
        ok = ok and packages[owner]["ok"]

    pending = planned if dry_run else ()
    actions = list(claim_conflicts) + plan_private(root)
    if harness_links:
        actions += plan_harness_links(root, home, base=base, planned=pending)
    actions += plan_legacy_shim(root, base, planned=pending)
    if ok and not dry_run:
        try:
            apply(actions)
        except OSError as error:
            raise click.ClickException(f"skills layout step failed: {error}") from error

    conflicts = [a for a in actions if a.kind == "conflict"]
    if as_json:
        click.echo(
            json.dumps(
                {
                    "schema_version": LAYOUT_SCHEMA,
                    "projection_schema": SCHEMA,
                    "layout_root": str(root),
                    "dry_run": dry_run,
                    "packages": packages,
                    "actions": [a.to_dict() for a in actions if a.kind != "ok"],
                    "conflicts": len(conflicts),
                    "ok": ok,
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        head = "Would install" if dry_run else "Installed"
        click.echo(f"{head} public skills under {root}/<pkg>/public/:")
        for owner, info in sorted(packages.items()):
            count = len(info.get("skills") or info.get("packages") or {})
            state = "" if dry_run or info.get("ok") else "  FAILED"
            click.echo(f"  {owner} -> {info['destination']} ({count} skills){state}")
        _echo_actions(actions, dry_run)
        if conflicts:
            click.echo(
                f"{len(conflicts)} conflict(s) left untouched; resolve them by hand.",
                err=True,
            )
    if not ok:
        for owner, info in packages.items():
            for finding in info.get("findings", ()):
                click.echo(
                    f"{owner}: {finding['code']} {finding['path']}: {finding['message']}",
                    err=True,
                )
        return 1
    return 0


__all__ = ["LAYOUT_SCHEMA", "run_layout_install"]
