"""STX-TQ008: a size limit in a test must not leave cut ``.pyc`` files.

A test that plays a full disk with ``RLIMIT_FSIZE`` also limits the ``.pyc``
files Python writes meanwhile. Python 3.11 keeps the cut file, and every later
program sharing that environment stops with "marshal data too short".

The limit is usually set in a small program held in a string, so the check
reads the test file itself and every such string.
"""

from __future__ import annotations

import ast
import re

_LIMIT_RE = re.compile(r"\bsetrlimit\(\s*(?:\w+\.)?RLIMIT_FSIZE\b")
_GUARD_RE = re.compile(r"\bsys\.dont_write_bytecode\s*=\s*True\b")
# The same guard from outside, for a child that is started anew.
_OUTSIDE_GUARDS = frozenset({"PYTHONDONTWRITEBYTECODE", "-B"})


def find_unguarded_size_limits(tree: ast.Module) -> list[tuple[int, int]]:
    """``(line, column)`` of each program's first size limit without a guard."""
    found: list[tuple[int, int]] = []
    if any(
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value in _OUTSIDE_GUARDS
        for node in ast.walk(tree)
    ):
        return found
    _walk(tree, False, found)
    return found


def _walk(node: ast.AST, guarded: bool, found: list[tuple[int, int]]) -> bool:
    """Visit in source order; return whether ``node`` left the guard set."""
    if isinstance(node, (ast.Constant, ast.JoinedStr)):
        _check_text(node, found)
        return guarded
    if _is_guard(node):
        return True
    if _is_limit(node) and not guarded:
        found.append((node.lineno, node.col_offset))
        return True  # one finding per program is enough
    inner = guarded
    for child in ast.iter_child_nodes(node):
        inner = _walk(child, inner, found)
    # What a function sets counts inside it, not for the code after it.
    is_scope = isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
    )
    return guarded if is_scope else inner


def _is_guard(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant)
        and node.value.value is True
        and any(
            isinstance(t, ast.Attribute) and t.attr == "dont_write_bytecode"
            for t in node.targets
        )
    )


def _is_limit(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Call) and node.args):
        return False
    return "setrlimit" == _last_name(node.func) and "RLIMIT_FSIZE" == _last_name(
        node.args[0]
    )


def _last_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def _check_text(node: ast.Constant | ast.JoinedStr, found) -> None:
    parts = node.values if isinstance(node, ast.JoinedStr) else [node]
    text = "".join(
        part.value
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
        else "{}"
        for part in parts
    )
    limit = _LIMIT_RE.search(text)
    if limit and not _GUARD_RE.search(text, 0, limit.start()):
        found.append((node.lineno, node.col_offset))
