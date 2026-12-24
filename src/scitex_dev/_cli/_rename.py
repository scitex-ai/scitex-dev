#!/usr/bin/env python3
"""``scitex-dev rename-symbols`` — bulk-rename CLI surface.

Extracted from ``_root.py`` for line-budget hygiene. The single
``register(main)`` entry-point attaches both the canonical
``rename-symbols`` command and the hidden ``rename`` deprecation alias
to the top-level click group.

Two ergonomic flags worth knowing:

- ``--allow-dirty`` skips the uncommitted-changes guard. Lets you chain
  multiple regex passes within one logical rename without committing
  between each pass. Restore from reviewed Git state or a verified backup;
  swapping search and replacement is not a general undo operation.
- ``--quiet`` (``-q``) emits a one-line ``N files / M matches /
  K collisions`` summary instead of the full ``RenameResult`` repr.
  Useful for chained renames and CI logs.
"""

from __future__ import annotations

import sys
from functools import partial

import click

from .._ecosystem.help_spec import CliHelp, Example, SpecCommand


def _checked_rename(fn, *, as_json, **kwargs):
    """Call ``fn`` and end with an error code when it returns a refusal.

    The rename functions report a refusal in ``RenameResult.error``, not as
    an exception, and ``wrap_as_cli`` only looks at exceptions.
    """
    data = fn(**kwargs)
    if data.error:
        from .._core.types import Result
        from ._utils import handle_result

        refusal = Result(success=False, data=data, error=data.error)
        sys.exit(handle_result(refusal, as_json=as_json))
    return data


def register(main: click.Group) -> None:
    """Attach rename commands to the top-level click group."""

    @main.command(
        "rename",
        hidden=True,
        context_settings={
            "ignore_unknown_options": True,
            "allow_extra_args": True,
        },
    )
    @click.pass_context
    def _rename_deprecated(ctx):
        """(deprecated) Renamed to ``rename-symbols``."""
        click.echo(
            "error: `scitex-dev rename` was renamed to `scitex-dev rename-symbols`.\n"
            "Re-run with: scitex-dev rename-symbols <old> <new> [...]",
            err=True,
        )
        ctx.exit(2)

    @main.command(
        "rename-symbols",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Bulk rename with cross-reference updates. Supports --regex.",
            description=(
                "--allow-dirty skips the uncommitted-changes guard, "
                "letting you chain multiple regex passes within one "
                "logical rename without committing between each pass. "
                "Restore from reviewed Git state or a verified backup; "
                "swapping search and replacement is not general undo. "
                "--quiet/-q emits a one-line 'N files / M "
                "matches / K collisions' summary instead of the full "
                "RenameResult repr.",
            ),
            examples=(
                Example(
                    "{prog} rename-symbols old_func new_func --dry-run",
                    "Preview a literal rename.",
                ),
                Example(
                    "{prog} rename-symbols old_func new_func --yes",
                    "Apply a literal rename.",
                ),
                Example(
                    r"{prog} rename-symbols 'old_(\w+)' 'new_\1' --regex --dry-run",
                    "Preview a regex rename.",
                ),
                Example(
                    "{prog} rename-symbols old new --regex --allow-dirty -q",
                    "Chain a regex pass without committing first.",
                ),
            ),
        ),
    )
    @click.argument("old_name")
    @click.argument("new_name")
    @click.option("--root", default=".", help="Root directory for rename.")
    @click.option("--dry-run", is_flag=True, help="Preview without renaming.")
    @click.option("--regex", is_flag=True, help="Treat pattern as Python regex.")
    @click.option(
        "--exclude",
        multiple=True,
        help="Exclude paths containing this substring. Repeatable.",
    )
    @click.option("--json", "as_json", is_flag=True, help="Output as structured JSON.")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
    @click.option(
        "--allow-dirty",
        is_flag=True,
        help=(
            "Skip the uncommitted-changes check. Lets you chain "
            "multiple regex passes within one logical rename without "
            "committing between each pass. Restore from reviewed Git "
            "state or a verified backup; swapping search and replacement "
            "is not a general undo operation."
        ),
    )
    @click.option(
        "--quiet",
        "-q",
        is_flag=True,
        help=(
            "Emit a one-line summary ('N files / M matches / "
            "K collisions') instead of the full RenameResult repr, plus "
            "a one-line stderr warning when paths were skipped "
            "(excluded, binary, not UTF-8, too large, unreadable). "
            "Useful for chained renames and CI logs."
        ),
    )
    def _rename_symbols(
        old_name,
        new_name,
        root,
        dry_run,
        regex,
        exclude,
        as_json,
        yes,
        allow_dirty,
        quiet,
    ):
        del yes  # accepted for §2; use --dry-run for preview
        extra_excludes = list(exclude) if exclude else []

        # Quiet mode short-circuits wrap_as_cli's RenameResult repr and
        # emits a one-line summary directly. JSON mode wins over quiet
        # because callers asked explicitly for the full envelope.
        if quiet and not as_json:
            from .. import execute_rename, preview_rename

            common = dict(
                pattern=old_name,
                replacement=new_name,
                directory=root,
                regex=regex,
                extra_excludes=extra_excludes,
            )
            if dry_run:
                result = preview_rename(**common)
            else:
                result = execute_rename(**common, force=allow_dirty)
            if result.error:
                click.echo(f"error: {result.error}", err=True)
                sys.exit(1)
            s = result.summary or {}
            verb = "would rename" if dry_run else "renamed"
            protected = s.get("content_protected", 0)
            protection_note = f" / {protected} protected lines" if protected else ""
            click.echo(
                f"{verb}: "
                f"{s.get('content_files', 0)} files / "
                f"{s.get('content_matches', 0)} matches / "
                f"{s.get('collisions', 0)} collisions{protection_note}"
            )
            by_reason = s.get("skipped_by_reason") or {}
            if by_reason:
                counts = ", ".join(f"{k}: {v}" for k, v in by_reason.items())
                click.echo(
                    f"warning: skipped {s.get('skipped', 0)} paths ({counts}); "
                    "rerun with --json for the list",
                    err=True,
                )
            sys.exit(0)

        from ._utils import wrap_as_cli

        if dry_run:
            from .. import preview_rename

            wrap_as_cli(
                partial(_checked_rename, preview_rename, as_json=as_json),
                as_json=as_json,
                pattern=old_name,
                replacement=new_name,
                directory=root,
                regex=regex,
                extra_excludes=extra_excludes,
            )
        else:
            from .. import execute_rename

            wrap_as_cli(
                partial(_checked_rename, execute_rename, as_json=as_json),
                as_json=as_json,
                pattern=old_name,
                replacement=new_name,
                directory=root,
                regex=regex,
                extra_excludes=extra_excludes,
                force=allow_dirty,
            )


# EOF
