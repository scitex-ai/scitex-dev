#!/usr/bin/env python3
"""`scitex-dev dev skills sync`: show agents the skills of the installed packages."""

import json

import click
import scitex_logging as slogging

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand

_logger = slogging.getLogger(__name__)

#: Page names per line; the rest is counted (``--json`` lists all).
_MAX_PAGES = 3


def _record_line(record: dict) -> str:
    """``owner/skill: installed 1.2, shown 1.1 (SKILL.md, 01_x.md)``."""
    if record["status"] == "missing":
        shown, note = "none", ""
    else:
        shown = record["shown_version"] or "without version"
        pages = record["pages"]
        more = len(pages) - _MAX_PAGES
        note = ", ".join(pages[:_MAX_PAGES]) + (f", {more} more" if more > 0 else "")
        note = f" ({note or 'no longer in the package'})"
    line = (
        f"{record['owner']}/{record['skill']}: installed "
        f"{record['package_version'] or 'unknown'}, shown {shown}{note}"
    )
    if record["action"] != "none":
        line += f" -> {record['action'].replace('failed', 'not refreshed')}"
    return line


def _echo_report(report) -> None:
    for record in report.outdated:
        click.echo(_record_line(record))
    for reason in sorted({r["detail"] for r in report.outdated if r.get("detail")}):
        click.echo(f"left as it is, with the rest of its package: {reason}")
    for link in report.links:
        tail = f" -> {link['action']}" if link["action"] != "none" else ""
        click.echo(f"link {link['path']}: {link['kind']}{tail}")
    for conflict in report.conflicts:
        click.echo(f"conflict: {conflict['detail']}")
    for item in report.kept:
        click.echo(f"left as it is: {item}")
    for status, label in (
        ("not-installed-here", "package not installed here"),
        ("not-judged", "disabled, in conflict or unreadable"),
    ):
        names = [
            f"{r['owner']}/{r['skill']}"
            for r in report.records
            if r["status"] == status
        ]
        if names:
            click.echo(f"not compared, {label}: {', '.join(names)}")
    if report.current:
        click.echo("All installed skill copies match their packages.")


def register(skills):
    @skills.command(
        "sync",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Show agents the skill pages of the installed packages.",
            description=(
                "Compares every copy under ~/.scitex/skills/<pkg>/public/, and "
                "the agent links to it, with the skill files of the packages "
                "installed in this environment. Installs what is outdated or "
                "missing (the code path of `dev skills install --package "
                "<pkg>`) and writes nothing when all is current. The version "
                "stamps of a copy are not compared; files that are not .md "
                "are. A package with a page edited by hand, and links that are "
                "not ours, stay as they are and are named. A skill that two "
                "packages bring is reported with both names; the rest is still "
                "refreshed. Copies whose package is not installed here are "
                "listed, not changed. --check changes nothing and exits 1 if "
                "anything is outdated, missing or in an unresolved conflict."
            ),
            examples=(
                Example("{prog} dev skills sync", "Refresh what is not current."),
                Example(
                    "{prog} dev skills sync --check",
                    "List what is not current and exit 1 (CI / doctor).",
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
    @click.option("--check", is_flag=True, help="Report; exit 1 if not current.")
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
            check_projections,
            sync_projections,
        )

        if check:
            report = check_projections(package)
        else:
            report = sync_projections(package, dry_run=dry_run)
        if package and not report.records:
            raise click.ClickException(f"no skills of a package named {package!r}")
        if as_json:
            click.echo(
                json.dumps(
                    {
                        "skills": report.records,
                        "stale": len(report.outdated),
                        "links": report.links,
                        "conflicts": report.conflicts,
                        "kept": report.kept,
                        "current": report.current,
                    },
                    indent=2,
                )
            )
        else:
            _echo_report(report)
        if check:
            code = 0 if report.current else 1
        else:
            code = 1 if report.failed or (report.unresolved and not dry_run) else 0
        click.get_current_context().exit(code)


__all__ = ["register"]
