"""Markdown (`*.md`) linting — extract fenced ``python`` code blocks
and lint each one.

Mirrors the shape of ``_ipynb.py``. Each fenced block is linted as if
it were its own file; the reported filepath is suffixed
``::block-N`` so downstream tooling can map back to source.

Structural rules (missing main guard, missing module docstring, etc.)
do not apply to README snippets, so the same skip set used for
notebook cells is applied here.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

# Same skip set as `_ipynb.py`. Notebook cells and README snippets are
# *interactive examples*, not scripts, so structural rules are noise.
_SNIPPET_SKIP_RULES = {
    "STX-S001",  # Missing @stx.session/@stx.module on main()
    "STX-S002",  # Missing `if __name__ == '__main__'` guard
    "STX-S003",  # Missing module docstring
    "STX-S004",  # Missing EOF marker
    "STX-S005",  # Missing timestamp
}

# An opening fence and its info string. After backticks the info string holds
# no backtick; otherwise the line is inline code.
_OPEN_RE = re.compile(r"[ \t]{0,3}(`{3,}(?=[^`]*$)|~{3,})[ \t]*(.*)")
_CLOSE_RE = re.compile(r"[ \t]{0,3}(`{3,}|~{3,})[ \t]*")
_PYTHON_RE = re.compile(r"(python|py)\b", re.IGNORECASE)


def _iter_python_blocks(text: str):
    """Yield ``(block_index, fence_line, body)`` for each python fence.

    ``fence_line`` is 1-indexed and points at the line *after* the
    opening fence so issue line numbers map back to source.

    Every fence is followed, also those of other languages, because the
    text inside a fence is content. A fence ends at a line with at least as
    many of the same characters, or at the end of the file.
    """
    idx = 0
    fence = ""
    is_python = False
    start = 0
    body: list[str] = []
    for line_no, line in enumerate(io.StringIO(text), 1):
        if not fence:
            opening = _OPEN_RE.fullmatch(line.rstrip("\n"))
            if opening:
                fence = opening[1]
                is_python = _PYTHON_RE.match(opening[2]) is not None
                start, body = line_no + 1, []
            continue
        closing = _CLOSE_RE.fullmatch(line.rstrip("\n"))
        if closing and closing[1].startswith(fence):
            if is_python:
                yield idx, start, "".join(body)
                idx += 1
            fence = ""
        else:
            body.append(line)
    if fence and is_python:
        yield idx, start, "".join(body)


def lint_md(path: Path, config=None) -> list:
    """Lint a markdown file's fenced ``python`` blocks.

    Issue filepaths are tagged ``"/path/to/README.md::block-N"``.
    """
    from .checker import lint_source

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []

    issues: list = []
    for idx, fence_line, body in _iter_python_blocks(text):
        if not body.strip():
            continue
        fake_path = f"{path}::block-{idx}"
        block_issues = lint_source(body, filepath=fake_path, config=config)
        # Filter snippet-irrelevant rules and shift line numbers so the
        # report points back at the markdown file's actual line.
        for iss in block_issues:
            if iss.rule.id in _SNIPPET_SKIP_RULES:
                continue
            iss.line = fence_line + (iss.line - 1)
            issues.append(iss)
    return issues


# EOF
