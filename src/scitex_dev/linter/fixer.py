"""Auto-fix SciTeX pattern issues in Python source code.

Currently handles:
  - S006: Insert missing INJECTED parameters into @stx.session functions.
  - IO001-IO003, IO007: Replace np.save/load, pd.read_csv, savefig with stx.io.
  - Style overrides: see ``_style_fixer``.

A fix is written only when it is proven to change nothing else (see
``_safe_edit``). A place that needs a person is left as it is and reported
through ``not_fixed``.
"""

__all__ = ["fix_file", "fix_source"]

import json
from pathlib import Path

from ._fix_io import fix_io
from ._fix_session import fix_session
from ._safe_edit import Note, parse, read_source, replace_file
from ._style_fixer import drop_style

# The 5 required INJECTED parameters (in canonical order) — default fallback
REQUIRED_INJECTED = ["CONFIG", "plt", "COLORS", "rngg", "logger"]


def fix_source(
    source: str,
    filepath: str = "<stdin>",
    config=None,
    not_fixed: list[Note] | None = None,
) -> str:
    """Auto-fix SciTeX issues in source code. Returns fixed source.

    ``not_fixed`` collects ``(line, reason)`` of each place that was left as it
    is. The lines are those of ``source``; line 0 stands for the whole text.
    """
    notes = not_fixed if not_fixed is not None else []
    try:
        if "\r" in source:
            raise ValueError("its line ends are mixed")
        parse(source)
    except (SyntaxError, ValueError) as exc:
        notes.append((0, f"not valid Python: {exc}"))
        return source

    required = config.required_injected if config else REQUIRED_INJECTED
    text = source
    for step in (lambda text: fix_session(text, required), fix_io, drop_style):
        fixed, left = step(text)
        if left and text != source:
            left = step(source)[1] or left  # line numbers of the original
        notes += left
        text = fixed
    return text


def _fix_notebook(path: Path, write: bool, config, notes: list[Note]) -> tuple:
    text, line_end = read_source(path)
    nb = json.loads(text)
    changed = False
    for number, cell in enumerate(nb.get("cells", []), start=1):
        if cell.get("cell_type") != "code":
            continue
        src_list = cell.get("source", [])
        src = "".join(src_list) if isinstance(src_list, list) else src_list
        left: list[Note] = []
        new_src = fix_source(src, filepath=str(path), config=config, not_fixed=left)
        notes += [(line, f"cell {number}: {reason}") for line, reason in left]
        if new_src != src:
            cell["source"] = new_src.splitlines(keepends=True)
            changed = True
    if write and changed:
        out = json.dumps(nb, indent=1, ensure_ascii=False) + "\n"
        replace_file(path, out, line_end)
    return (nb, changed)


def fix_file(
    filepath: str,
    write: bool = True,
    config=None,
    not_fixed: list[Note] | None = None,
) -> tuple:
    """Fix a file in place. Returns (fixed_source, changed).

    Supports ``.py`` and ``.ipynb``. Notebooks are dispatched to
    ``_fix_notebook``; the returned ``fixed_source`` is the parsed
    notebook dict in that case. ``not_fixed`` collects ``(line, reason)`` of
    each place that was left as it is (in a notebook, the line in its cell).

    The file is replaced as a whole. ``ValueError`` when it cannot be read as
    UTF-8 text or as a notebook.
    """
    notes = not_fixed if not_fixed is not None else []
    path = Path(filepath)
    if not path.exists() or not path.is_file():
        return ("", False)

    if path.suffix == ".ipynb":
        return _fix_notebook(path, write, config, notes)

    original, line_end = read_source(path)
    fixed = fix_source(original, filepath=str(path), config=config, not_fixed=notes)
    changed = fixed != original
    if write and changed:
        replace_file(path, fixed, line_end)
    return (fixed, changed)
