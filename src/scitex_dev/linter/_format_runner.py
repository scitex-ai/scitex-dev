"""Implementation of `scitex-dev lint format-files`.

Handles both ``.py`` and ``.ipynb`` so the click handler in
``cli.py`` stays small. Both go through
``fixer.fix_file``, which also replaces the file.

Returns an exit code:
- ``0`` — clean (no changes needed) or fixes applied
- ``1`` — `--check` mode found files that would be changed, or a file could
  not be read
- ``2`` — bad path

With ``as_json``, stdout is one JSON object: ``path``, ``files`` (one entry
per checked file: ``file``, ``changed``, ``written``, and ``diff`` when asked
for, and ``not_fixed`` with ``line`` and ``reason`` of each place that was left as
it is), ``changed`` (how many files) and ``error``.
"""

from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

import click


def run(path: str, check: bool, diff: bool, dry_run: bool, as_json: bool) -> int:
    from ._collect import collect_files
    from .config import load_config
    from ._safe_edit import read_source
    from .fixer import fix_file

    rows: list[dict] = []

    def _say(line: str) -> None:
        if not as_json:
            click.echo(line)

    def _emit_json(error: str | None = None) -> None:
        if as_json:
            changed_rows = [row for row in rows if row["changed"]]
            report = {
                "path": path,
                "files": rows,
                "changed": len(changed_rows),
                "error": error,
            }
            click.echo(json.dumps(report, indent=2))

    config = load_config(path)
    target = Path(path)
    if not target.exists():
        click.echo(f"Error: {path} not found", err=True)
        _emit_json(f"{path} not found")
        return 2

    files = collect_files(target, config=config)
    if not files:
        click.echo(f"No Python or notebook files found in {path}", err=True)
        _emit_json()
        return 0

    changed = left_count = unread = 0
    writes = not (check or dry_run)
    for f in files:
        notes: list = []
        try:
            before = read_source(f)[0]
            fixed, did_change = fix_file(
                str(f), write=writes, config=config, not_fixed=notes
            )
        except ValueError as exc:  # not UTF-8, or a damaged notebook
            unread += 1
            notes, did_change = [(0, f"cannot be read: {exc}")], False
        row = {
            "file": str(f),
            "changed": did_change,
            "written": did_change and writes,
        }
        rows.append(row)
        if notes:
            left_count += len(notes)
            row["not_fixed"] = [
                {"line": line, "reason": reason} for line, reason in sorted(notes)
            ]
        for line, reason in sorted(notes):
            _say(f"Not fixed {f}:{line}: {reason}" if line else f"Not fixed {f}: {reason}")
        if not did_change:
            continue
        changed += 1
        if diff and f.suffix != ".ipynb":
            d = difflib.unified_diff(
                before.splitlines(keepends=True),
                fixed.splitlines(keepends=True),
                fromfile=str(f),
                tofile=str(f),
            )
            if as_json:
                row["diff"] = "".join(d)
            else:
                sys.stdout.writelines(d)
        _say(f"{'Fixed' if writes else 'Would fix'} {f}")

    _emit_json()
    if left_count:
        _say(f"\n{left_count} place(s) not fixed: see above")
    if unread:
        return 1
    if changed == 0:
        _say("No file changed" if left_count else "All files clean")
        return 0
    if check:
        _say(f"\n{changed} file(s) would be changed")
        return 1
    if dry_run:
        _say(f"\n{changed} file(s) would be fixed (dry-run)")
        return 0
    _say(f"\n{changed} file(s) fixed")
    return 0


# EOF
