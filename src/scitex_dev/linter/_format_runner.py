"""Implementation of `scitex-dev lint format-files`.

Handles both ``.py`` and ``.ipynb`` so the click handler in
``cli.py`` stays small. Notebooks are dispatched through
``fixer.fix_file`` (which round-trips JSON); ``.py`` files reuse
``fix_source`` so ``--diff`` keeps working.

Returns an exit code:
- ``0`` — clean (no changes needed) or fixes applied
- ``1`` — `--check` mode found files that would be changed
- ``2`` — bad path

With ``as_json``, stdout is one JSON object: ``path``, ``files`` (one entry
per checked file: ``file``, ``changed``, ``written``, and ``diff`` when asked
for), ``changed`` (how many files) and ``error``.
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
    from .fixer import fix_file, fix_source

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

    changed = 0
    writes = not (check or dry_run)
    for f in files:
        if f.suffix == ".ipynb":
            _, did_change = fix_file(str(f), write=writes, config=config)
            rows.append(
                {
                    "file": str(f),
                    "changed": did_change,
                    "written": did_change and writes,
                }
            )
            if did_change:
                changed += 1
                verb = "Fixed" if writes else "Would fix"
                _say(f"{verb} {f}")
            continue

        original = f.read_text(encoding="utf-8")
        fixed = fix_source(original, filepath=str(f), config=config)
        row = {"file": str(f), "changed": fixed != original, "written": False}
        rows.append(row)
        if fixed == original:
            continue
        changed += 1
        if diff:
            d = difflib.unified_diff(
                original.splitlines(keepends=True),
                fixed.splitlines(keepends=True),
                fromfile=str(f),
                tofile=str(f),
            )
            if as_json:
                row["diff"] = "".join(d)
            else:
                sys.stdout.writelines(d)
        if not writes:
            _say(f"Would fix {f}")
        else:
            f.write_text(fixed, encoding="utf-8")
            row["written"] = True
            _say(f"Fixed {f}")

    _emit_json()
    if changed == 0:
        _say("All files clean")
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
