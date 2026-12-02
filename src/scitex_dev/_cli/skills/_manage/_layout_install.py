#!/usr/bin/env python3
"""Default ``skills install``: build ``~/.scitex/skills/<pkg>/{public,private}/``.

1. Install each owning package's public skills into ``<pkg>/public/``.
2. Report private skills already present under ``<pkg>/private/``.
3. Link every skill into ``~/.claude/skills/`` and ``~/.codex/skills/``.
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
from ....skill_registry import SCHEMA, SkillRegistryError
from ._helpers import _require_untracked_destination
from ._projection_finalize import install_result_dict

LAYOUT_SCHEMA = "scitex-skills-layout/1"


def _owners(package, source):
    """Map owning distribution -> namespaces it will install."""
    if source == "pypi":
        if package is None:
            raise click.UsageError(
                "--source pypi needs --package (or an explicit --directory)"
            )
        return {normalize_distribution_name(package): []}
    from ...._ecosystem._skills.skills import list_skills

    try:
        listed = list_skills(package=package)
    except SkillRegistryError as error:
        raise click.ClickException(str(error)) from error
    owners: dict[str, list[str]] = {}
    for namespace, entries in sorted(listed.items()):
        owners.setdefault(entries[0]["owner"], []).append(namespace)
    if package is not None and not owners:
        raise click.ClickException(f"no installed skill provider named {package!r}")
    return owners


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
    owners = _owners(package, source)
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
            package=owner,
            clean=clean,
            source=source,
            link=link,
            force_copy=no_link,
        )
        packages[owner] = install_result_dict(finalized, exported, target)
        ok = ok and packages[owner]["ok"]

    pending = planned if dry_run else ()
    actions = plan_private(root)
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
