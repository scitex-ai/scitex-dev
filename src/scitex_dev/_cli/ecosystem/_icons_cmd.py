"""`scitex-dev ecosystem icons list|validate|show` subcommands.

Thin Click layer over :mod:`scitex_dev.icons` (the package icon registry).
"""

from __future__ import annotations

import json

import click

from ..._ecosystem.help_spec import CliHelp, Example, SpecCommand, SpecGroup


def register_icons_command(ecosystem_group):
    """Attach the `icons` group to the given Click ecosystem group."""

    @ecosystem_group.group(
        "icons",
        cls=SpecGroup,
        help_spec=CliHelp(
            summary="Package icon registry: list, validate, show.",
            description=(
                (
                    "Each package ships its icon as package data "
                    "(<pkg>/_assets/icon.svg + icon.toml). This group reads "
                    "those files from installed packages, so every consumer "
                    "uses the owner's icon instead of a copy."
                ),
            ),
            examples=(
                Example("{prog} ecosystem icons list --json", "Registry as JSON."),
                Example("{prog} ecosystem icons validate scitex-clew", "One package."),
                Example("{prog} ecosystem icons validate --path .", "A checkout."),
                Example("{prog} ecosystem icons show scitex-writer --svg", "SVG text."),
            ),
        ),
    )
    def icons_group():
        """Package icon registry."""

    @icons_group.command(
        "list",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="List installed packages that ship an icon.",
            examples=(Example("{prog} ecosystem icons list --json", "As JSON."),),
        ),
    )
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    @click.option("--check", is_flag=True, help="Include validation findings per icon.")
    def icons_list(as_json, check):
        from ...icons import catalog

        data = catalog(with_findings=check)
        if as_json:
            click.echo(json.dumps(data, indent=2))
            return
        if not data["icons"]:
            click.echo("No installed package ships an icon.")
            return
        for entry in data["icons"]:
            flag = " (provisional)" if entry["provisional"] else ""
            state = ""
            if check:
                state = "  ok" if entry["valid"] else "  INVALID"
            click.echo(
                f"{entry['package']:<28} {entry['licence']:<18} "
                f"{entry['source']}{flag}{state}"
            )

    @icons_group.command(
        "validate",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Validate package icons (all installed when none given).",
            exit_codes=((0, "all valid"), (1, "an error finding")),
            examples=(
                Example("{prog} ecosystem icons validate", "Every installed icon."),
                Example("{prog} ecosystem icons validate --path .", "This checkout."),
            ),
        ),
    )
    @click.argument("packages", nargs=-1)
    @click.option(
        "--path",
        "paths",
        multiple=True,
        type=click.Path(exists=True, file_okay=False),
        help="A source checkout or package directory to validate (repeatable).",
    )
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    @click.pass_context
    def icons_validate(ctx, packages, paths, as_json):
        from pathlib import Path

        from ...icons import is_valid, list_icons, validate

        targets = list(packages) + [Path(p) for p in paths]
        if not targets:
            targets = list_icons()
        results = []
        for target in targets:
            label = getattr(target, "package", None) or str(target)
            findings = validate(target)
            results.append(
                {"package": label, "valid": is_valid(findings), "findings": findings}
            )
        failed = any(not r["valid"] for r in results)
        if as_json:
            click.echo(json.dumps({"results": results, "valid": not failed}, indent=2))
        else:
            if not results:
                click.echo("No installed package ships an icon.")
            for r in results:
                head = "ok" if r["valid"] else "INVALID"
                click.echo(f"{r['package']}: {head}")
                for f in r["findings"]:
                    click.echo(f"  {f['level']:<7} {f['code']} {f['message']}")
        ctx.exit(1 if failed else 0)

    @icons_group.command(
        "show",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Show one package's icon record (or its SVG text).",
            exit_codes=((0, "found"), (2, "no icon for that package")),
            examples=(
                Example("{prog} ecosystem icons show clew", "Record."),
                Example("{prog} ecosystem icons show clew --svg", "SVG text."),
            ),
        ),
    )
    @click.argument("package")
    @click.option("--svg", "as_svg", is_flag=True, help="Print the SVG text.")
    @click.option("--mono", is_flag=True, help="With --svg, the mono variant.")
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    @click.pass_context
    def icons_show(ctx, package, as_svg, mono, as_json):
        from ...icons import IconNotFoundError, get

        try:
            record = get(package)
        except IconNotFoundError as exc:
            click.echo(f"error: {exc}", err=True)
            ctx.exit(2)
            return
        if as_svg:
            click.echo(record.read_svg(mono=mono), nl=False)
            return
        data = record.to_dict()
        if as_json:
            click.echo(json.dumps(data, indent=2))
            return
        for key, value in data.items():
            if value not in (None, "", {}):
                click.echo(f"{key:<15} {value}")

    @icons_group.command(
        "audit-readmes",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Report READMEs that embed the retired rectangular logo.",
            description=(
                (
                    "Report-only (always exits 0). Each PATH is a markdown file "
                    "or a directory; for a directory, its README* files and "
                    "those of its immediate subdirectories are scanned."
                ),
            ),
            examples=(
                Example("{prog} ecosystem icons audit-readmes ~/proj", "All repos."),
                Example("{prog} ecosystem icons audit-readmes README.md --json", "JSON."),
            ),
        ),
    )
    @click.argument("paths", nargs=-1, type=click.Path(exists=True))
    @click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
    def icons_audit_readmes(paths, as_json):
        from pathlib import Path

        from ...icons._brand import find_retired_logo_refs

        files: list = []
        for raw in paths or (".",):
            p = Path(raw)
            if p.is_file():
                files.append(p)
                continue
            for d in [p, *sorted(c for c in p.iterdir() if c.is_dir())]:
                files.extend(sorted(d.glob("README*")))
        hits = []
        for f in files:
            refs = find_retired_logo_refs(f)
            if refs:
                hits.append(
                    {
                        "file": str(f),
                        "refs": [{"line": n, "src": s} for n, s in refs],
                    }
                )
        if as_json:
            click.echo(
                json.dumps(
                    {"scanned": len(files), "embedding": len(hits), "files": hits},
                    indent=2,
                )
            )
            return
        for h in hits:
            for r in h["refs"]:
                click.echo(f"{h['file']}:{r['line']}: {r['src']}")
        click.echo(f"{len(hits)} of {len(files)} README files embed the retired logo")

    return icons_group
