#!/usr/bin/env python3
"""`scitex-dev skills audit-layout` — placement check for the skill layout."""

from __future__ import annotations

import json
from pathlib import Path

import click

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand


def register(skills):
    @skills.command(
        "audit-layout",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Flag skills placed outside skills/<pkg>/{public,private}/.",
            description=(
                "SL-001: a SKILL.md outside skills/<pkg>/{public,private}/<skill>/. "
                "SL-002: a *-private or personal skill on a public/ side. "
                "Scans --root (default $SCITEX_DIR or ~/.scitex); --allow "
                "accepts extra paths (relative to --root or absolute). "
                "Exit 1 when anything is flagged."
            ),
            examples=(
                Example("{prog} dev skills audit-layout", "Audit ~/.scitex."),
                Example(
                    "{prog} dev skills audit-layout --root src/.scitex "
                    "--allow agent-container/.agents --json",
                    "Audit a tracked dotfiles tree with an extra allowed root.",
                ),
            ),
        ),
    )
    @click.option(
        "--root",
        "scan_root",
        type=click.Path(file_okay=False),
        default=None,
        help="SciTeX directory to scan (default: $SCITEX_DIR or ~/.scitex).",
    )
    @click.option(
        "--allow",
        multiple=True,
        help="Accept SKILL.md files under this path (repeatable).",
    )
    @click.option(
        "--personal",
        multiple=True,
        help="Personal namespace flagged on public sides (repeatable; "
        "default: ywatanabe).",
    )
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    def audit_layout_cmd(scan_root, allow, personal, as_json):
        from ...._ecosystem._skills.layout import scitex_dir
        from ...._ecosystem._skills.layout_audit import (
            DEFAULT_PERSONAL,
            audit_layout,
        )

        root = Path(scan_root) if scan_root else scitex_dir()
        findings = audit_layout(
            root, allow=allow, personal=personal or DEFAULT_PERSONAL
        )
        if as_json:
            click.echo(
                json.dumps(
                    {
                        "root": str(root),
                        "findings": [f.to_dict() for f in findings],
                        "ok": not findings,
                    },
                    indent=2,
                )
            )
        else:
            for finding in findings:
                click.echo(f"{finding.code} {finding.path}: {finding.message}")
            click.echo(f"{len(findings)} finding(s) under {root}", err=True)
        click.get_current_context().exit(1 if findings else 0)


__all__ = ["register"]
