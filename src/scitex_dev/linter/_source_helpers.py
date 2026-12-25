"""Source-level helper predicates for the SciTeX linter.

Extracted from ``checker.py`` to keep that module under the line-count cap.
``checker.py`` re-exports these names, so existing imports keep working
unchanged — notably ``from .checker import _is_allowed_by_comment`` in
``_fm_checker`` and the public ``is_script`` in the linter API list.
"""

import re
from pathlib import Path

from ._project_parts import project_parts

__all__ = ["is_script", "_is_allowed_by_comment", "_STX_ALLOW_RE"]


def is_script(filepath: str, config=None) -> bool:
    """Check if file is a script (not a library module).

    Uses config.library_patterns and config.library_dirs to determine
    which files are library modules (exempt from script-only rules).
    """
    from .config import load_config, matches_library_pattern

    if config is None:
        config = load_config(start_path=filepath)

    path = Path(filepath)
    name = path.name

    # Check filename against library patterns (e.g., __*__.py, test_*.py)
    if matches_library_pattern(name, config):
        return False

    # Check if file is inside a library directory (e.g., src/)
    parts = project_parts(path)
    for lib_dir in config.library_dirs:
        if not lib_dir:
            continue
        if lib_dir in parts:
            return False
        library = Path(lib_dir)
        if (library.is_absolute() or library == Path(".")) and (
            path.resolve().is_relative_to(library.resolve())
        ):
            return False

    # Check if file is inside a script directory (e.g., scripts/)
    # These are utility scripts called by shell, not SciTeX session scripts
    for script_dir in config.script_dirs:
        if script_dir in parts:
            return False

    return True


# STX-allow regex.
#
# Before 2026-06-14 this was ``r"#\s*stx-allow\b(?::?\s*(.+))?"`` — the
# greedy ``.+`` captured EVERYTHING after the colon, including prose. So
# ``# stx-allow: STX-P006  (prose explanation)`` parsed the ids string as
# ``"STX-P006  (prose explanation)"``, the comma-split saw a single
# element that didn't equal ``STX-P006``, and the suppression silently
# failed. Operators kept hitting this when annotating with reasons inline
# (neurovista elevation 2026-06-14, item 6).
#
# Tightened regex captures ONLY characters valid in a rule-id list:
# uppercase letters, digits, dash, comma, whitespace. Stops at the first
# non-matching character so inline prose after the ids is ignored.
# Supported forms (now correct):
#
#   x  # stx-allow                         → bare; suppress ALL
#   x  # stx-allow: STX-S003               → suppress STX-S003
#   x  # stx-allow: STX-S003, STX-I001     → suppress both
#   x  # stx-allow: STX-S003  (because foo) → suppress STX-S003; ignore prose
#
#   x  # stx-allow: fallback (reason: …)   → no rule id; suppresses NOTHING
#
# The colon is captured on its own, so that a colon without an id can be
# told from no colon at all. Only the second one allows every rule.
_STX_ALLOW_RE = re.compile(r"#\s*stx-allow\b(:\s*([A-Z0-9\-,\s]*))?")


def _is_allowed_by_comment(source_line: str, rule_id: str) -> bool:
    """Check if a source line has a ``# stx-allow`` comment suppressing *rule_id*.

    Supported forms::

        x = 1  # stx-allow                     → suppresses ALL rules on this line
        x = 1  # stx-allow: STX-S003           → suppresses STX-S003
        x = 1  # stx-allow: STX-S003, STX-I001 → suppresses both
    """
    if not source_line:
        return False
    m = _STX_ALLOW_RE.search(source_line)
    if m is None:
        return False
    if m.group(1) is None:
        return True  # bare ``# stx-allow`` suppresses everything
    ids_str = m.group(2)
    allowed = {s.strip() for s in ids_str.split(",")}
    return rule_id in allowed
