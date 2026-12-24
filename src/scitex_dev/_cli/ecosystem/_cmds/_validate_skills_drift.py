#!/usr/bin/env python3
"""ecosystem `validate-skills-drift` -- do the skill pages still say what the code does?"""

import json
import sys

import click
import scitex_logging as slogging

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand

_console = slogging.getPlainConsole(__name__)


def register(ecosystem):
    @ecosystem.command(
        "validate-skills-drift",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Compare the skill pages of released packages with their code.",
            description=(
                "Installs the newest release of each package into an environment "
                "of its own, looks for empty pages and for commands, options and "
                "imports that do not exist, and lets a sealed AI (through sac) "
                "read the pages against the code. Without a PACKAGE it takes "
                "those released since their last inspection and the one that "
                "waits longest, never a version that was inspected already. "
                "Writes findings.json, notes.md and report.md per package and "
                "one card for the maintainer when something was found; corrects "
                "nothing. The card goes to the agent named like the package, or "
                "as maintainers.yaml in the result folder says. Results older "
                "than 90 days are deleted; inspected.json stays. Exit 0 = "
                "nothing found, 1 = findings, 3 = something could not run.",
            ),
            examples=(
                Example(
                    "{prog} ecosystem validate-skills-drift --max 3",
                    "What the daily job runs.",
                ),
                Example(
                    "{prog} ecosystem validate-skills-drift scitex-io --no-cards",
                    "Look at one package again; write no card.",
                ),
                Example(
                    "{prog} ecosystem validate-skills-drift --dry-run",
                    "Show what is next; start nothing.",
                ),
            ),
        ),
    )
    @click.argument("packages", nargs=-1, metavar="[PACKAGE]...")
    @click.option(
        "--max",
        "limit",
        type=click.IntRange(min=1),
        default=3,
        show_default=True,
        help="How many packages to take when none is named.",
    )
    @click.option(
        "--results",
        type=click.Path(file_okay=False),
        default="~/.scitex/dev/runtime/skills-drift",
        show_default=True,
        help="Folder that keeps one folder per run, and what was inspected.",
    )
    @click.option(
        "--reader",
        envvar="SCITEX_DEV_SKILLS_DRIFT_READER",
        default="sac",
        show_default=True,
        help="Command that starts sac [env: SCITEX_DEV_SKILLS_DRIFT_READER].",
    )
    @click.option(
        "--guide",
        type=click.Path(dir_okay=False),
        envvar="SCITEX_DEV_SKILLS_DRIFT_GUIDE",
        help="Markdown table (| date | package |) of inspections made before "
        "this command had its own list [env: SCITEX_DEV_SKILLS_DRIFT_GUIDE].",
    )
    @click.option(
        "--cards/--no-cards", default=True, show_default=True, help="Write the cards."
    )
    @click.option("--dry-run", is_flag=True, help="Show what is next; start nothing.")
    @click.option("--json", "json_out", is_flag=True, help="Emit JSON output.")
    def ecosystem_validate_skills_drift(
        packages, limit, results, reader, guide, cards, dry_run, json_out
    ):
        from ...._skills_drift import _releases
        from ...._skills_drift._reader import Reader
        from ...._skills_drift._run import FAILURES, Round, plan

        known = _releases.ecosystem_packages()
        if unknown := sorted(set(packages) - set(known)):
            raise click.UsageError(f"not in the ecosystem: {', '.join(unknown)}")
        try:
            reader = Reader(reader)
            if not dry_run:
                reader.check()
            wanted = {n: known[n] for n in packages} or known
            releases, absent, errors = _releases.newest_releases(wanted)
            folder = _folder(results)
            waiting = releases if packages else plan(releases, folder, guide)
            store = _open_board() if cards and not dry_run else None
        except (*FAILURES, ImportError) as error:
            _finish({"exit_code": 3, "reason": str(error)}, json_out)
        limit = len(packages) or limit
        asked = {"not_on_pypi": absent, "pypi_errors": errors}
        if dry_run:
            chosen = [f"{r.package} {r.version}" for r in waiting]
            shown = {"dry_run": True, "next": chosen[:limit], "waiting": len(chosen)}
            _finish(
                {"exit_code": 0, **shown, **asked, "results": str(folder)}, json_out
            )
        code, report = Round(reader, folder, store).run(waiting, limit)
        if errors or (packages and absent):
            code = 3
        _finish({**report, "exit_code": code, **asked}, json_out)


def _folder(results):
    from pathlib import Path

    return Path(results).expanduser().resolve()


def _open_board():
    from ...._ecosystem._pypi_publication._cards import ScitexCardsStore

    return ScitexCardsStore()


def _finish(report, json_out):
    if json_out:
        _console.emit(json.dumps(report, ensure_ascii=False))
        sys.exit(report["exit_code"])
    for key, value in report.items():
        if key != "packages":
            _console.emit(f"{key}: {value}")
    for entry in report.get("packages", []):
        words = [entry["package"], entry["version"], entry["state"]]
        details = [entry.get("kinds"), entry.get("reason"), entry.get("card")]
        _console.emit("  ".join(str(w) for w in [*words, *details] if w))
    sys.exit(report["exit_code"])
