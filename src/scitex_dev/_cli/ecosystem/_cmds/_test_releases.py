#!/usr/bin/env python3
"""ecosystem `test-releases` -- the newest releases of all packages, tested together."""

import json
import sys

import click
import scitex_logging as slogging

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand

_console = slogging.getPlainConsole(__name__)


def register(ecosystem):
    @ecosystem.command(
        "test-releases",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Install the newest PyPI releases together and test their seams.",
            description=(
                "Runs on one compute node through Slurm (8 CPUs, 16 GB, low "
                "priority, about 10 minutes). Installs the newest release of "
                "every SciTeX package into one new environment, takes the "
                "tests of exactly those versions, runs those that cross "
                "package borders, and asks every registered PreToolUse guard, "
                "of the agents and of the node's own sessions, about one "
                "planted bad call. In a second environment, with scitex "
                "and no extras, it tries the commands a new user tries. Writes result.json, logs "
                "and JUnit files; results older than 30 days are deleted. "
                "Exit 0 = nothing failed, 1 = a seam failed, 3 = something "
                "could not run. Parts that were not tested are listed with "
                "their reason and count as neither passed nor failed.",
            ),
            examples=(
                Example(
                    "{prog} ecosystem test-releases --host scitex-compute-01",
                    "What the nightly job runs.",
                ),
                Example(
                    "{prog} ecosystem test-releases --host scitex-compute-01 --dry-run",
                    "Show the Slurm call; start nothing.",
                ),
            ),
        ),
    )
    @click.option("--host", required=True, help="Compute node, as Slurm names it.")
    @click.option(
        "--results",
        type=click.Path(file_okay=False),
        default="~/.scitex/dev/runtime/release-tests",
        show_default=True,
        help="Folder that keeps one folder per run.",
    )
    @click.option("--dry-run", is_flag=True, help="Show the call; start nothing.")
    @click.option("--json", "json_out", is_flag=True, help="Emit JSON output.")
    def ecosystem_test_releases(host, results, dry_run, json_out):
        from ...._release_tester import _slurm

        if dry_run:
            command = _slurm.srun_command(host)
            shown = [w if "\n" not in w else "<program>" for w in command]
            _emit({"dry_run": True, "command": shown, "results": results}, json_out)
            return
        code, folder = _slurm.start(host, results)
        file = folder / "out/result.json"
        found = json.loads(file.read_text()) if file.is_file() else {}
        report = {
            "exit_code": code,
            "verdict": found.get("verdict", "could not run"),
            "totals": found.get("totals"),
            "folder": str(folder),
        }
        _emit(report, json_out)
        sys.exit(code)


def _emit(report, json_out):
    if json_out:
        _console.emit(json.dumps(report))
        return
    for key, value in report.items():
        _console.emit(f"{key}: {value}")
