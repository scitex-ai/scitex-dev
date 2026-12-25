"""Edit Python text and prove that nothing else changed.

A fixer names each change as a :class:`Change`: the text edits, and the same
change made on the syntax tree. :func:`apply_changes` writes the edits into the
text, reads the result again, and accepts it only when

* it compiles,
* its syntax tree is exactly the expected one, and
* every comment of the original is still there.

A change that fails this is left out and reported as a :data:`Note`.
"""

from __future__ import annotations

import ast
import io
import os
import shutil
import tempfile
import tokenize
import warnings
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

#: ``(line, reason)`` of a place that was not fixed.
Note = tuple[int, str]


@dataclass
class Change:
    """One change, as text and as syntax tree."""

    line: int
    label: str
    #: ``(start, end, new_text)`` in characters of the source.
    edits: list[tuple[int, int, str]] = field(default_factory=list)
    #: Makes the same change on ``list(ast.walk(tree))`` of a fresh tree.
    mutate: Callable[[list], None] = lambda nodes: None


class Positions:
    """Turn ``(line, byte column)`` of the syntax tree into a character index."""

    def __init__(self, text: str):
        self._lines = text.split("\n")
        self.starts = [0]
        for line in self._lines:
            self.starts.append(self.starts[-1] + len(line) + 1)

    def at(self, line: int, byte_column: int) -> int:
        before = self._lines[line - 1].encode("utf-8")[:byte_column]
        return self.starts[line - 1] + len(before.decode("utf-8"))

    def span(self, node: ast.AST) -> tuple[int, int]:
        return (
            self.at(node.lineno, node.col_offset),
            self.at(node.end_lineno, node.end_col_offset),
        )


def parse(text: str) -> ast.Module:
    """Parse and compile ``text``; ``SyntaxError`` or ``ValueError`` when it is not Python.

    ``ast.parse`` alone accepts text that Python refuses to run, such as a
    ``from __future__`` import that is not at the top.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(text)
        compile(
            text,
            "<fixed>",
            "exec",
            # Notebook cells may await at the top level.
            flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
            dont_inherit=True,
        )
    return tree


def comments(text: str) -> Counter:
    """Count every comment of ``text``."""
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return Counter(tok.string for tok in tokens if tok.type == tokenize.COMMENT)


def _edited(text: str, edits: list[tuple[int, int, str]]) -> str:
    out, cursor, deleting = [], 0, False
    for start, end, new in sorted(edits, key=lambda edit: edit[0]):
        if start < cursor:
            if not (deleting and new == ""):
                raise ValueError("it overlaps another change")
            cursor = max(cursor, end)  # two deletions share a comma
            continue
        out += [text[cursor:start], new]
        cursor, deleting = end, new == ""
    return "".join(out) + text[cursor:]


def _attempt(text: str, changes: list[Change]) -> tuple[str, str]:
    """Return ``(new_text, "")``, or ``("", why it was refused)``."""
    try:
        new = _edited(text, [edit for change in changes for edit in change.edits])
        found = parse(new)
        if comments(new) != comments(text):
            return "", "a comment would be lost"
    except (SyntaxError, ValueError, tokenize.TokenError) as exc:
        return "", f"the result would not be valid Python ({exc})"
    expected = ast.parse(text)
    nodes = list(ast.walk(expected))
    for change in changes:
        change.mutate(nodes)
    if ast.dump(found) != ast.dump(expected):
        return "", "the result would mean something else"
    return new, ""


def apply_changes(text: str, changes: list[Change]) -> tuple[str, list[Note]]:
    """Apply every change that can be proven; return the text and the others."""
    if not changes:
        return text, []
    new, refused = _attempt(text, changes)
    if not refused:
        return new, []
    accepted: list[Change] = []
    notes: list[Note] = []
    best = text
    for change in changes:
        new, refused = _attempt(text, [*accepted, change])
        if refused:
            notes.append((change.line, f"{change.label}: {refused}"))
        else:
            accepted.append(change)
            best = new
    return best, notes


def read_source(path: Path) -> tuple[str, str]:
    """Return ``(text, line_end)``; ``text`` uses ``\\n`` where the file has CRLF.

    A file that mixes line ends keeps its ``\\r`` characters in ``text``.
    """
    text = path.read_bytes().decode("utf-8")
    crlf = text.count("\r\n")
    if crlf and crlf == text.count("\n") == text.count("\r"):
        return text.replace("\r\n", "\n"), "\r\n"
    return text, "\n"


def replace_file(path: Path, text: str, line_end: str = "\n") -> None:
    """Replace ``path`` as a whole; a crash leaves the old file, never half a one."""
    target = path.resolve()  # keep a link a link
    data = text if line_end == "\n" else text.replace("\n", line_end)
    handle, name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copymode(target, name)
        os.replace(name, target)
    except BaseException:
        os.unlink(name)
        raise


# EOF
