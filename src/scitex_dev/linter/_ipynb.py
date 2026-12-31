"""Jupyter notebook (.ipynb) linting support — extract code cells and lint.

Scholar-linter Phase 1 for issue #7. Phase 2 (notebook-specific rules
like `NB001`: raw-matplotlib in code cell) to follow in a dedicated
checker class.

Uses stdlib `json` — no nbformat dependency. Each code cell is linted
independently by reusing `lint_source`; the reported filepath is
suffixed `::cell-N` so downstream tooling can parse cell locations
back.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# Rules that don't make sense per-cell in a notebook context.
# Notebooks are interactive; they have no `__main__` guard, no shebang,
# and rarely a top-level docstring per cell.
_NOTEBOOK_SKIP_RULES = {
    "STX-S001",  # Missing shebang
    "STX-S002",  # Missing `if __name__ == '__main__'` guard
    "STX-S003",  # Missing module docstring
    "STX-S004",  # Missing EOF marker
    "STX-S005",  # Missing timestamp
}


#: Cell magics whose body is still Python.
_PYTHON_CELL_MAGICS = {
    *("capture", "prun", "time", "timeit", "matplotlib"),
    *("python", "python3", "pypy", "debug"),
}
_MAGIC_LINE = re.compile(r"^(\s*)(?:[%!].*|\?.*|[\w.]+\?{1,2}\s*)$")
_MAGIC_VALUE = re.compile(r"^(\s*[\w., ]+=\s*)[%!].*$")


def as_python(source: str) -> str | None:
    """The cell without its IPython commands, line numbers unchanged.

    ``None`` when the cell is written in another language (``%%bash``).
    """
    lines = source.split("\n")
    first = next((n for n, line in enumerate(lines) if line.strip()), 0)
    if lines[first].startswith("%%"):
        if lines[first][2:].split(" ")[0].strip() not in _PYTHON_CELL_MAGICS:
            return None
    lines = [_MAGIC_LINE.sub(r"\1pass", line) for line in lines]
    return "\n".join(_MAGIC_VALUE.sub(r"\1None", line) for line in lines)


def lint_ipynb(path: Path, config=None) -> list:
    """Lint a Jupyter notebook by extracting code cells and running
    `lint_source` on each. Returns a flat list of Issue objects.

    Issue filepaths are of the form ``"/path/to/notebook.ipynb::cell-N"``.
    """
    from ._unreadable import not_checked, problem_in
    from .checker import lint_source

    try:
        notebook = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [not_checked(f"cannot read notebook: {exc}")]

    cells = notebook.get("cells") if isinstance(notebook, dict) else None
    if not isinstance(cells, list):
        return [not_checked("not a notebook: expected a list of cells")]

    issues: list = []
    for i, cell in enumerate(cells):
        if not isinstance(cell, dict):
            issues.append(not_checked(f"cell {i}: expected an object"))
            continue
        if cell.get("cell_type") != "code":
            continue
        source = cell.get("source")
        if isinstance(source, list) and all(isinstance(line, str) for line in source):
            source = "".join(source)
        if not isinstance(source, str):
            issues.append(not_checked(f"cell {i}: expected source text"))
            continue
        if not source.strip():
            continue
        # Only a cell that is not plain Python is rewritten: a string may hold
        # a line that begins with `%`.
        if problem_in(source)[0]:
            source = as_python(source)
            if source is None:
                continue
        line, reason = problem_in(source)
        if line:
            issues.append(not_checked(f"cell {i}: {reason}", line))
            continue
        fake_path = f"{path}::cell-{i}"
        cell_issues = lint_source(source, filepath=fake_path, config=config)
        issues.extend(
            iss for iss in cell_issues if iss.rule.id not in _NOTEBOOK_SKIP_RULES
        )
    return issues


# EOF
