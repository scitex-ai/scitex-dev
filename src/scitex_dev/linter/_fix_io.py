"""Turn plain np.save/np.load, pd.read_csv and savefig calls into stx.io calls.

Only a call that says nothing beyond the file and the data is turned. A call
with options, or one whose file type cannot be read off the call, stays as it
is and is reported: ``stx.io`` picks the format from the file name, and it does
not take the options of numpy, pandas or matplotlib one for one.
"""

from __future__ import annotations

import ast
import ntpath
import re

from ._safe_edit import Change, Note, Positions, apply_changes, comments

_FIGURE_TYPES = {"png", "pdf", "svg", "jpg", "jpeg", "tif", "tiff"}

#: ``method`` -> (modules or None for any object, number of arguments, file types)
_CALLS = {
    "savefig": (None, 1, _FIGURE_TYPES),
    "save": (("np", "numpy"), 2, {"npy"}),
    "load": (("np", "numpy"), 1, {"npy", "npz"}),
    "read_csv": (("pd", "pandas"), 1, {"csv"}),
}


def _file_type(node: ast.expr) -> str:
    """Return the file type the path expression shows (``"csv"``), or ``""``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if "://" in node.value:
            return ""
        found = re.search(r"\.([A-Za-z0-9]+)$", node.value)
        return found.group(1).lower() if found else ""
    if isinstance(node, ast.JoinedStr) and node.values:
        if any(
            isinstance(part, ast.Constant) and "://" in str(part.value)
            for part in node.values
        ):
            return ""
        return _file_type(node.values[-1])
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
        return _file_type(node.right)
    if isinstance(node, ast.Call) and node.args and not node.keywords:
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in {"Path", "join", "str"}:
            return _file_type(node.args[-1])
    return ""


def _is_candidate(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    func = node.func
    if func.attr not in _CALLS or not isinstance(func.value, ast.Name):
        return False
    modules = _CALLS[func.attr][0]
    if modules is None:
        return func.value.id not in ("stx", "scitex")
    return func.value.id in modules


def _why_not(node: ast.Call, source: str) -> str:
    """Return why this call stays as it is, or ``""``."""
    _, count, types = _CALLS[node.func.attr]
    if node.keywords:
        names = ", ".join(kw.arg or "**" for kw in node.keywords)
        return f"it has options that stx.io may not keep ({names})"
    if len(node.args) != count or any(isinstance(a, ast.Starred) for a in node.args):
        return f"it does not have exactly {count} plain argument(s)"
    if _file_type(node.args[0]) not in types:
        return (
            f"the call does not show a file name ending in .{'/.'.join(sorted(types))}"
        )
    if count == 2 and comments(f"({ast.get_source_segment(source, node)})"):
        return "a comment stands between its arguments, which would change places"
    return ""


def _attribute(name: str) -> ast.expr:
    return ast.parse(f"stx.io.{name}", mode="eval").body


def _relative_prefix(path: ast.expr, literal: str) -> int | None:
    """Find where to insert ./ in a plain, unanchored filename literal."""
    if not isinstance(path, ast.Constant) or not isinstance(path.value, str):
        return None
    if path.value.startswith(("/", "./", "../", "~", "\\")):
        return None
    if ntpath.splitdrive(path.value)[0]:
        return None
    opening = re.match(r"""[rRuU]?(?:'{3}|"{3}|'|")""", literal)
    return opening.end() if opening else None


def _change(index: int, node: ast.Call, source: str, at: Positions) -> Change:
    method, owner = node.func.attr, node.func.value.id
    new_name = "load" if method in ("load", "read_csv") else "save"
    edits = [(*at.span(node.func), f"stx.io.{new_name}")]
    path_start, path_end = at.span(node.args[0])
    literal = source[path_start:path_end]
    prefix = _relative_prefix(node.args[0], literal)
    if method == "savefig":
        edits.append((path_start, path_start, f"{owner}, "))
    elif method == "save":
        second = at.span(node.args[1])
        edits.append((path_start, path_end, source[slice(*second)]))
        if prefix is not None:
            literal = literal[:prefix] + "./" + literal[prefix:]
        edits.append((*second, literal))
    if prefix is not None and method != "save":
        insert_at = path_start + prefix
        edits.append((insert_at, insert_at, "./"))

    def mutate(nodes: list) -> None:
        call = nodes[index]
        if prefix is not None:
            call.args[0].value = "./" + call.args[0].value
        if method == "savefig":
            call.args.insert(0, call.func.value)
        elif method == "save":
            call.args.reverse()
        call.func = _attribute(new_name)

    return Change(node.lineno, f"{owner}.{method}", edits, mutate)


def _stx_import(tree: ast.Module) -> int:
    """Return the line of a module-level ``import scitex as stx``, or 0."""
    bodies = [tree.body]
    bodies += [node.body for node in tree.body if isinstance(node, ast.Try)]
    for statement in (statement for body in bodies for statement in body):
        if isinstance(statement, ast.Import) and any(
            (alias.name, alias.asname) == ("scitex", "stx") for alias in statement.names
        ):
            return statement.lineno
    return 0


def _stx_is_something_else(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names = [node.id]
        elif isinstance(node, ast.arg):
            names = [node.arg]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [
                alias.asname or alias.name.partition(".")[0]
                for alias in node.names
                if not (isinstance(node, ast.Import) and alias.name == "scitex")
            ]
        else:
            continue
        if "stx" in names:
            return True
    return False


def _import_change(tree: ast.Module, at: Positions) -> Change:
    """``import scitex as stx`` before the first statement that may follow it."""
    place = 0
    if ast.get_docstring(tree, clean=False) is not None:
        place = 1
    while (
        isinstance(tree.body[place], ast.ImportFrom)
        and tree.body[place].module == "__future__"
    ):
        place += 1
    statement = tree.body[place]
    decorators = getattr(statement, "decorator_list", [])
    line = min([statement.lineno, *(item.lineno for item in decorators)])
    start = at.starts[line - 1]
    text = "import scitex as stx\n"

    def mutate(nodes: list) -> None:
        nodes[0].body.insert(place, ast.parse(text).body[0])

    return Change(line, "import scitex as stx", [(start, start, text)], mutate)


def fix_io(source: str) -> tuple[str, list[Note]]:
    """Return the fixed text and the calls that stay as they are."""
    tree = ast.parse(source)
    found = [node for node in ast.walk(tree) if _is_candidate(node)]
    if not found:
        return source, []
    if _stx_is_something_else(tree):
        reason = "the name stx already means something else in this file"
        return source, [(node.lineno, f"savefig/load/save: {reason}") for node in found]

    notes = [
        (node.lineno, f"{node.func.value.id}.{node.func.attr}: {why}")
        for node in found
        if (why := _why_not(node, source))
    ]
    text, first_line = source, 0
    while True:
        tree, at = ast.parse(text), Positions(text)
        ready = {
            index: node
            for index, node in enumerate(ast.walk(tree))
            if _is_candidate(node) and not _why_not(node, text)
        }
        # Inner calls first: np.save moves the text of its arguments.
        changes = [
            _change(index, node, text, at)
            for index, node in ready.items()
            if not any(
                inner is not node and inner in ready.values()
                for inner in ast.walk(node)
            )
        ]
        new, refused = apply_changes(text, changes)
        notes += refused
        if new == text:
            break
        first_line = min([change.line for change in changes] + [first_line or 10**9])
        text = new
        if refused:
            break
    if text == source:
        return source, notes

    tree = ast.parse(text)
    if not 0 < _stx_import(tree) <= first_line:
        text, refused = apply_changes(text, [_import_change(tree, Positions(text))])
        if refused:
            return source, notes + refused
    return text, notes


# EOF
