"""AST-based fixes for style-override rules and non-reproducible calls.

Targets a specific class of safe edits — pure deletions, no substitutions
— so a regex-style `linewidth=0.8` cannot be partially eaten the way
non-greedy regex does.

Rules covered:
- ``STX-FM002`` — drops standalone ``plt.tight_layout()`` lines
- ``STX-P004``  — drops standalone ``plt.show()`` lines
- ``STX-P006``  — drops ``s=`` kwarg in ``scatter`` / ``stx_scatter`` calls
- ``STX-P007``  — drops ``fontsize=`` kwarg from any call
- ``STX-P008``  — drops ``figsize=`` kwarg from any call
- ``STX-P009``  — drops ``linewidth=`` / ``lw=`` kwarg from any call, except
  a string literal (e.g. figrecipe's ``lw="signal"``): matplotlib takes only
  numbers there, so a string is a named style token resolved by the plotting
  library, not a hard-coded override, and dropping it would silently change
  the drawn width

A deletion is written only when the result still parses, differs in nothing but
the deleted part, and keeps every comment (see ``_safe_edit``). The others are
left out and reported.
"""

from __future__ import annotations

import ast

from ._safe_edit import Change, Note, Positions, apply_changes

_DROP_KWARGS = ("fontsize", "figsize", "linewidth", "lw")
_WIDTH_KWARGS = ("linewidth", "lw")
_SCATTER_NAMES = ("scatter", "stx_scatter")
_DROP_LINE_CALLS = (
    ("plt", "tight_layout"),
    ("plt", "show"),
)


def _is_string_literal(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _is_dropped(keyword: ast.keyword, function_name: str) -> bool:
    if keyword.arg == "s":
        return function_name in _SCATTER_NAMES
    if keyword.arg in _WIDTH_KWARGS and _is_string_literal(keyword.value):
        return False  # a named style token (lw="signal"), not an override
    return keyword.arg in _DROP_KWARGS


def _with_its_comma(source: str, start: int, end: int) -> tuple[int, int]:
    """Widen ``start:end`` by the one comma that has to go with the kwarg."""
    before = start
    while before > 0 and source[before - 1] in " \t":
        before -= 1
    previous = source[before - 1] if before else ""
    if previous == ",":
        return before - 1, end
    after = end
    while after < len(source) and source[after] in " \t":
        after += 1
    if after == len(source) or source[after] != ",":
        return start, end
    after += 1
    while after < len(source) and source[after] in " \t":
        after += 1
    if previous == "\n" and source[after : after + 1] == "\n":
        return before, after + 1  # it had a line of its own
    return start, after


def _kwarg_changes(tree: ast.AST, source: str, at: Positions) -> list[Change]:
    changes = []
    for index, node in enumerate(ast.walk(tree)):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        for keyword in node.keywords:
            if not _is_dropped(keyword, name):
                continue

            def mutate(nodes, index=index, arg=keyword.arg):
                call = nodes[index]
                call.keywords = [kw for kw in call.keywords if kw.arg != arg]

            start, end = _with_its_comma(source, *at.span(keyword))
            label = f"{keyword.arg}= in {name or 'a call'}"
            changes.append(Change(keyword.lineno, label, [(start, end, "")], mutate))
    return changes


def _line_call_changes(
    tree: ast.AST, source: str, at: Positions
) -> tuple[list[Change], list[Note]]:
    """Whole-line deletions for FM002/P004, and the calls that have to stay."""
    changes, notes = [], []
    for index, parent in enumerate(ast.walk(tree)):
        for name in ("body", "orelse", "finalbody"):
            block = getattr(parent, name, None)
            if not isinstance(block, list):
                continue
            found = [place for place, item in enumerate(block) if _is_line_call(item)]
            for place in found:
                node = block[place]
                start, end = at.span(node)
                line_start = at.starts[node.lineno - 1]
                line_end = min(at.starts[node.end_lineno], len(source))
                label = f"plt.{node.value.func.attr}()"
                if (source[line_start:start] + source[end:line_end]).strip():
                    reason = "something else stands on its line"
                    notes.append((node.lineno, f"{label}: {reason}"))
                elif len(found) == len(block) and not isinstance(parent, ast.Module):
                    reason = "nothing else is in its block"
                    notes.append((node.lineno, f"{label}: {reason}"))
                else:

                    def mutate(nodes, index=index, name=name, node=node):
                        items = getattr(nodes[index], name)
                        items[:] = [
                            item
                            for item in items
                            if (item.lineno, item.col_offset)
                            != (node.lineno, node.col_offset)
                        ]

                    edits = [(line_start, line_end, "")]
                    changes.append(Change(node.lineno, label, edits, mutate))
    return changes, notes


def _is_line_call(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
        return False
    func = node.value.func
    return (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and (func.value.id, func.attr) in _DROP_LINE_CALLS
    )


def drop_style(source: str) -> tuple[str, list[Note]]:
    """Return the source without the overrides, and what had to stay."""
    tree, at = ast.parse(source), Positions(source)
    lines, notes = _line_call_changes(tree, source, at)
    text, refused = apply_changes(source, _kwarg_changes(tree, source, at) + lines)
    return text, notes + refused


def fix_style(source: str) -> str:
    """Apply all style-override deletions. Returns the new source.

    Source that is not Python is returned unchanged.
    """
    try:
        return drop_style(source)[0]
    except (SyntaxError, ValueError):
        return source


# EOF
