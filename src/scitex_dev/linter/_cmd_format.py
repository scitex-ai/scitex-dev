"""CLI handler for the 'format' subcommand."""

import difflib
import sys
from pathlib import Path

import scitex_logging as slogging

from ._safe_edit import read_source
from .fixer import fix_file

log = slogging.getLogger(__name__)

console = slogging.getConsole(f"{__name__}.console")


def register(subparsers) -> None:
    p = subparsers.add_parser(
        "format",
        help="Auto-fix SciTeX pattern issues",
        description="Auto-fix SciTeX pattern issues (e.g. insert missing INJECTED parameters).",
    )
    p.add_argument("path", help="Python file or directory to format")
    p.add_argument(
        "--check",
        action="store_true",
        help="Check if changes needed without writing (exit 1 if changes needed)",
    )
    p.add_argument("--diff", action="store_true", help="Show diff of changes")
    p.set_defaults(func=cmd_format)


def cmd_format(args) -> int:
    from .cli import _collect_files
    from .config import load_config

    config = load_config(args.path)
    target = Path(args.path)
    if not target.exists():
        log.error(f"{args.path} not found")
        return 2

    files = _collect_files(target, config=config)
    if not files:
        log.warning(f"No Python files found in {args.path}")
        return 0

    changed_count = 0
    for f in files:
        notes: list = []
        original = read_source(f)[0]
        fixed, changed = fix_file(
            str(f), write=not args.check, config=config, not_fixed=notes
        )
        for line, reason in notes:
            log.warning(f"Not fixed {f}:{line}: {reason}")
        if changed:
            changed_count += 1
            if args.diff and f.suffix != ".ipynb":
                diff = difflib.unified_diff(
                    original.splitlines(keepends=True),
                    fixed.splitlines(keepends=True),
                    fromfile=str(f),
                    tofile=str(f),
                )
                sys.stdout.writelines(diff)
            if not args.check:
                console.info(f"Fixed {f}")
            else:
                console.info(f"Would fix {f}")

    if changed_count == 0:
        console.info("All files clean")
        return 0

    if args.check:
        console.info(f"\n{changed_count} file(s) would be changed")
        return 1

    console.info(f"\n{changed_count} file(s) fixed")
    return 0
