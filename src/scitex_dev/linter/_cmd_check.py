"""``scitex-dev linter validate-files`` (+ deprecated `check-files`/`check`
aliases) command + its helpers.

Extracted from ``cli.py`` (which crossed the 512-line budget when the
``--new-only`` baseline gate landed). The command is registered onto the
root group via :func:`register`. ``_do_check`` is re-exported from
``cli`` for back-compat with callers/tests that import it from there.

Renamed from ``check-files`` (2026-07-11, audit-cli §1f): ``check`` is a
non-canonical synonym for the ecosystem-wide ``validate`` verb. Both
``check-files`` and the older ``check`` alias stay registered as
warn-phase deprecated aliases (see ``cli.py``) so existing pre-commit /
CI invocations across the ecosystem keep working.

The ``--new-only`` / ``--baseline`` flags are the SAFETY PAIR for the
research-mode severity promotion (#264 / #265): under ``--new-only`` only
NEWLY-introduced findings keep their promoted ``error`` severity (and so
block the post-edit hook), while PRE-EXISTING findings present at the
baseline ref are capped to ``warning`` (visible, non-blocking). See
``_new_only`` for the classification, which mirrors PR #261's diff-aware
``ecosystem audit-all`` identity (line-number-agnostic, content-keyed).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import click

from .._ecosystem.help_spec import CliHelp, Example, SpecCommand
from ._forbid_new_only import FORBIDDEN_NEW_ONLY
from .checker import lint_file
from .config import load_config
from .formatter import format_issue, format_summary, to_json
from .rules import SEVERITY_ORDER


def _collect_files(path: Path, recursive: bool = True, config=None) -> list:
    """Collect Python and Jupyter notebook files from a path."""
    from ._collect import collect_files

    return collect_files(path, recursive=recursive, config=config)


def _baseline_issues_for(filepath, baseline, config):
    """Lint the BASELINE content of ``filepath`` at git ref ``baseline``.

    Returns the issue list of the file as it existed at ``baseline``, or
    ``[]`` when the file is untracked / absent there (every current
    finding is then "new"). Routed through ``lint_source`` so the same
    rule corpus + config applies to the baseline text.
    """
    from ._new_only import baseline_source

    src = baseline_source(Path(filepath), baseline)
    if src is None:
        return []
    from .checker import lint_source

    return lint_source(src, filepath=str(filepath), config=config)


def _do_check(
    paths, as_json, no_color, severity, category, new_only=False, baseline="HEAD"
):
    """Lint one path or several; one report, one exit code for all of them."""
    if isinstance(paths, (str, Path)):
        paths = (paths,)
    use_color = not no_color and sys.stdout.isatty()
    min_sev = SEVERITY_ORDER[severity]
    categories = set(category.split(",")) if category else None

    # file -> (depth, configuration) of the path it was found under. A file under
    # several paths takes the deepest one, so their order does not matter.
    files = {}
    for path in paths:
        target = Path(path)
        if not target.exists():
            click.echo(f"Error: {path} not found", err=True)
            return 2
        config = load_config(path)
        found = _collect_files(target, config=config)
        if not found:
            click.echo(f"No Python files found in {path}", err=True)
        depth = len(Path(os.path.abspath(target)).parts)
        for f in found:
            if f not in files or depth > files[f][0]:
                files[f] = (depth, config)
    if not files:
        return 0

    from ._exemptions import file_exemptions

    all_results = {}
    # File-level exemption pragmas (`_exemptions.py`) are AUDITABLE, not silent: every
    # applied one is listed in the output (text block / JSON `_meta`),
    # whether or not the file has remaining findings.
    exemptions = []
    for f, (_, config) in files.items():
        exemptions.extend((str(f), ex) for ex in file_exemptions(f))
        issues = lint_file(str(f), config=config)
        if new_only:
            # Cap PRE-EXISTING errors (present at the baseline ref) to
            # warnings so only NEWLY-introduced errors keep blocking. This
            # is the safety pair for the #265 severity promotion — legacy
            # debt stays visible (warn) but never wedges an edit.
            from ._new_only import apply_new_only

            baseline_issues = _baseline_issues_for(f, baseline, config)
            issues = apply_new_only(issues, baseline_issues)
        issues = [
            i
            for i in issues
            if SEVERITY_ORDER[i.rule.severity] >= min_sev
            and (categories is None or i.rule.category in categories)
        ]
        if issues:
            all_results[str(f)] = issues

    # Rule categories that never ran (missing plugin / unmet `requires=`).
    # Folded into the VERDICT below — a preamble warning on stderr is not
    # a result, and an agent that reads only the result would otherwise
    # take "clean" to mean "clean on the whole rule corpus" when it means
    # "clean on the rules that ran". Never affects the exit code: a
    # missing OPTIONAL plugin is not a lint failure.
    from ._health import describe_skips, skipped_categories

    skips = skipped_categories()

    if as_json:
        combined = {fp: to_json(issues, fp) for fp, issues in all_results.items()}
        # Top-level metadata under a key that cannot collide with a file
        # entry (every other key is a str(Path) ending in .py/.ipynb).
        # Always present, so an agent can branch on the FIELD rather than
        # having to detect the absence of one.
        combined["_meta"] = {
            "skipped_category_count": len(skips),
            "skipped_categories": skips,
            "all_rules_ran": not skips,
            "exemptions": [{"file": fp, **ex.to_dict()} for fp, ex in exemptions],
        }
        click.echo(json.dumps(combined, indent=2))
        has_errors = any(
            any(i.rule.severity == "error" for i in issues)
            for issues in all_results.values()
        )
        return 2 if has_errors else (1 if all_results else 0)

    if not all_results:
        msg = "All files clean"
        if skips:
            msg = "All files clean ON THE RULES THAT RAN"
        if use_color:
            click.echo(f"\033[92m{msg}\033[0m")
        else:
            click.echo(msg)
        for line in describe_skips(skips):
            click.echo(line)
        _echo_exemptions(exemptions)
        return 0

    has_errors = False
    for filepath, issues in all_results.items():
        for issue in issues:
            click.echo(format_issue(issue, filepath, color=use_color))
            if issue.rule.severity == "error":
                has_errors = True
        click.echo(format_summary(issues, filepath, color=use_color))
        click.echo()
    for line in describe_skips(skips):
        click.echo(line)
    _echo_exemptions(exemptions)
    return 2 if has_errors else 1


def _echo_exemptions(exemptions) -> None:
    """List applied file-level exemptions (never affects the exit code)."""
    if not exemptions:
        return
    click.echo(f"File-level exemptions (stx-allow-file): {len(exemptions)}")
    for fp, ex in exemptions:
        click.echo(f"  {fp}:{ex.line}  {', '.join(ex.rule_ids)}  reason: {ex.reason}")


def register(main_group):
    """Attach the ``validate-files`` command to ``main_group``."""

    @main_group.command(
        "validate-files",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Check Python files for SciTeX pattern compliance.",
            examples=(
                Example("{prog} linter validate-files src/", "Lint a source tree."),
                Example(
                    "{prog} linter validate-files scripts/ tests/",
                    "Lint several paths in one run.",
                ),
                Example(
                    "{prog} linter validate-files my_script.py --json",
                    "Machine-readable findings.",
                ),
                Example(
                    "{prog} linter validate-files src/ --severity error --no-color",
                    "Errors only, plain output.",
                ),
                Example(
                    "{prog} linter validate-files tests/ --json",
                    "Inspect test findings as structured JSON.",
                ),
            ),
        ),
    )
    @click.argument("paths", type=click.Path(), nargs=-1, required=True)
    @click.option(
        "--json", "as_json", is_flag=True, default=False, help="Output as JSON."
    )
    @click.option(
        "--no-color", is_flag=True, default=False, help="Disable colored output."
    )
    @click.option(
        "--severity",
        type=click.Choice(["error", "warning", "info"]),
        default="info",
        help="Minimum severity to report (default: info).",
    )
    @click.option(
        "--category",
        default=None,
        help="Filter by category (comma-separated: structure,import,io,plot,stats).",
    )
    @click.option(
        "--new-only",
        "new_only",
        is_flag=True,
        default=False,
        help=(
            "FORBIDDEN. Operator ruling 2026-08-18: 「--new-only は禁止です！！！ "
            "いかなるパッケージも、です。」 Passing this flag now FAILS. It "
            "capped pre-existing findings to warning, which is how a package "
            "stops honouring a shared rule without anyone deciding to."
        ),
    )
    @click.option(
        "--baseline",
        default="HEAD",
        show_default=True,
        help=(
            "Git ref whose content defines the PRE-EXISTING baseline for "
            "--new-only. Untracked files have an empty baseline (all findings "
            "are new)."
        ),
    )
    def validate_files(
        paths, as_json, no_color, severity, category, new_only, baseline
    ):
        if new_only:
            raise click.UsageError(FORBIDDEN_NEW_ONLY)
        sys.exit(
            _do_check(
                paths,
                as_json,
                no_color,
                severity,
                category,
                new_only=new_only,
                baseline=baseline,
            )
        )

    return validate_files


# EOF
