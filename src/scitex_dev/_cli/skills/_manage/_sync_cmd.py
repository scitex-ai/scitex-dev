#!/usr/bin/env python3
"""`scitex-dev dev skills sync`: refresh installed skill copies that lag their packages."""

import json

import click
import scitex_logging as slogging

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand

_logger = slogging.getLogger(__name__)


def register(skills):
    @skills.command(
        "sync",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Refresh installed skill copies that differ from their packages.",
            description=(
                "Compares every copy under ~/.scitex/skills/<pkg>/public/ "
                "with the skill files of the package installed in this "
                "environment and reinstalls the stale ones (the code path of "
                "`dev skills install --package <pkg>`). Copies whose package is "
                "not installed here are reported, not changed. --check "
                "changes nothing and exits 1 if any copy is stale."
            ),
            examples=(
                Example("{prog} dev skills sync", "Refresh every stale skill copy."),
                Example(
                    "{prog} dev skills sync --check",
                    "Exit 1 if any installed copy is stale (CI / doctor).",
                ),
                Example(
                    "{prog} dev skills sync --package figrecipe --dry-run",
                    "Show what would be refreshed for one package.",
                ),
            ),
        ),
    )
    @click.option("--package", default=None, help="Only this distribution.")
    @click.option("--dry-run", is_flag=True, help="Report; change nothing.")
    @click.option("--check", is_flag=True, help="Report; exit 1 if any copy is stale.")
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    @click.option(
        "--yes",
        "-y",
        is_flag=True,
        help="Compatibility flag; this command does not prompt.",
    )
    def skills_sync(package, dry_run, check, as_json, yes):
        del yes  # accepted for §2 compliance; --dry-run / --check preview
        from ...._ecosystem._skills.projection_sync import (
            projection_status,
            sync_projections,
        )

        if check:
            records = projection_status(package)
            for r in records:
                r["action"] = "none"
        else:
            records = sync_projections(package, dry_run=dry_run)
        stale = [r for r in records if r["status"] == "stale"]
        if as_json:
            click.echo(json.dumps({"skills": records, "stale": len(stale)}, indent=2))
        else:
            for r in records:
                if r["status"] == "current":
                    continue
                click.echo(
                    f"{r['owner']}/{r['skill']}: {r['status']}"
                    + (f" -> {r['action']}" if r["action"] != "none" else "")
                )
            if not stale:
                click.echo("All installed skill copies match their packages.")
        failed = [r for r in records if r.get("action") == "failed"]
        if failed or (check and stale):
            click.get_current_context().exit(1)


__all__ = ["register"]
