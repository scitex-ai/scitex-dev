#!/usr/bin/env python3
"""``scitex-dev ecosystem audit-pypi-publication`` -- tagged but never on PyPI.

For every repository of the organisation, compares the highest PEP 440
``v*`` tag with PyPI's PEP 691 simple index and reports a release that
has been tagged for longer than the threshold (default 24h) without
reaching PyPI. Read-only by default. ``--write-cards`` opens/updates one
blocked card per (repository, tag) and resolves cards whose tag shipped;
``--notify`` mails every finding in one ops notice (scitex-notification
profile ``ops``: From no-reply@ To dev@). ``--dry-run`` previews both.

Exit: 0 = nothing unpublished, 1 = findings, 2 = a repository could not
be audited or a card/mail delivery failed (never a quiet pass).

It is the command the daily ``scitex-dev-pypi-publication-audit`` timer
runs (see ``_ecosystem_jobs._provider``). The last line of the text
output is a greppable ``PYPI-UNPUBLISHED: <N> ...`` summary.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import click

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand

EXIT_FINDINGS = 1
EXIT_FAILURE = 2


def register(ecosystem) -> None:
    @ecosystem.command(
        "audit-pypi-publication",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Report releases tagged (v*) but not on PyPI for more than 24h.",
            description=(
                "Compares each repository's highest PEP 440 v* tag with the "
                "PEP 691 simple index. Exit 0 = clean, 1 = findings, 2 = a "
                "repository or a delivery failed. Exceptions live in the "
                "config (default_config.yaml; host override "
                "~/.scitex/dev/pypi-publication-audit.yaml).",
            ),
            examples=(
                Example(
                    "{prog} ecosystem audit-pypi-publication --json",
                    "Read-only report.",
                ),
                Example(
                    "{prog} ecosystem audit-pypi-publication --write-cards --notify --dry-run",
                    "Preview the cards and the ops mail.",
                ),
                Example(
                    "{prog} ecosystem audit-pypi-publication --write-cards --notify",
                    "What the daily timer runs.",
                ),
            ),
        ),
    )
    @click.option("--json", "json_out", is_flag=True, help="Emit JSON output.")
    @click.option("--org", default=None, help="GitHub organisation (default: config).")
    @click.option(
        "--repo", "repos", multiple=True, help="Audit only these repositories."
    )
    @click.option(
        "--config",
        "config_path",
        type=click.Path(dir_okay=False),
        default=None,
        help="Config override file.",
    )
    @click.option(
        "--threshold-hours",
        type=float,
        default=None,
        help="Age before a missing tag is a finding (default: config, 24).",
    )
    @click.option(
        "--write-cards",
        is_flag=True,
        help="Open/update one card per finding; resolve shipped ones.",
    )
    @click.option(
        "--notify", is_flag=True, help="Mail every finding in one ops notice."
    )
    @click.option(
        "--dry-run",
        is_flag=True,
        help="With --write-cards/--notify: preview, write and send nothing.",
    )
    def audit_pypi_publication(
        json_out, org, repos, config_path, threshold_hours, write_cards, notify, dry_run
    ):
        from dataclasses import replace

        from ...._ecosystem import _pypi_publication as audit

        cfg = audit.load_config(config_path)
        if org:
            cfg = replace(cfg, org=org)
        if threshold_hours is not None:
            cfg = replace(cfg, threshold_hours=threshold_hours)
        now = datetime.now(timezone.utc)
        results = audit.run_audit(
            cfg,
            audit.GhCliSource(),
            audit.fetch_pypi_versions,
            now=now,
            only=tuple(repos),
        )
        report = build_report(cfg, results, now)
        if write_cards:
            report["cards"] = _deliver(
                lambda: audit.write_cards(
                    results, cfg.card, audit.ScitexCardsStore(), now, dry_run=dry_run
                ),
                report,
            )
        findings = [r for r in results if r.is_alert]
        if notify and findings:
            report["notify"] = _deliver(
                lambda: audit.send_alert(
                    findings,
                    cfg.org,
                    profile=cfg.notify.profile,
                    dedupe_window_hours=cfg.notify.dedupe_window_hours,
                    dry_run=dry_run,
                ),
                report,
            )
        emit_report(report, json_out)
        sys.exit(select_exit_code(report))


def build_report(cfg, results, now) -> dict:
    """The structured result (the ``--json`` payload)."""
    from ...._ecosystem._pypi_publication import summarize_results

    return {
        "org": cfg.org,
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "threshold_hours": cfg.threshold_hours,
        "counts": summarize_results(results),
        "findings": [r.to_dict() for r in results if r.is_alert],
        "results": [r.to_dict() for r in results],
        "errors": [f"{r.repo}: {r.detail}" for r in results if r.klass == "error"],
    }


def _deliver(action, report: dict):
    """Run a delivery step; a failure is recorded in ``errors``, never swallowed."""
    try:
        return action()
    except Exception as exc:  # noqa: BLE001 -- reported and turned into exit 2
        report["errors"].append(f"delivery: {type(exc).__name__}: {exc}"[:400])
        return {"error": f"{type(exc).__name__}: {exc}"[:400]}


def select_exit_code(report: dict) -> int:
    if report["errors"]:
        return EXIT_FAILURE
    return EXIT_FINDINGS if report["findings"] else 0


def emit_report(report: dict, json_out: bool) -> None:
    if json_out:
        click.echo(json.dumps(report, indent=2, default=str))
        return
    for row in report["results"]:
        if row["class"] in ("ok",):
            continue
        tag = row.get("tag") or "-"
        click.echo(
            f"{row['class']:<22} {row['repo']:<34} {tag:<14} {row.get('detail') or ''}"
        )
    for action in report.get("cards") or []:
        if isinstance(action, dict) and "card_id" in action:
            mode = " (dry-run, nothing written)" if action.get("dry_run") else ""
            click.echo(f"card {action['action']}{mode}: {action['card_id']}")
    if report.get("notify"):
        click.echo(f"notify: {report['notify'].get('status') or report['notify']}")
    for err in report["errors"]:
        click.echo(f"ERROR {err}", err=True)
    counts = report["counts"]
    click.echo(
        f"PYPI-UNPUBLISHED: {len(report['findings'])} finding(s) across "
        f"{sum(counts.values())} repo(s) in {report['org']} "
        f"(ok={counts['ok']} pending={counts['tagged-pending']} "
        f"no-pypi={counts['no-pypi']} errors={counts['error']})"
    )


# EOF
