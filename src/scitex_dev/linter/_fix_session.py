"""Add the missing INJECTED parameters to ``@stx.session`` functions (S006).

The signature is not built anew: parameters are put into the text that is
there, so annotations, the return type, comments and a body on the same line
stay what they are.
"""

from __future__ import annotations

import ast
import io
import tokenize

from ._safe_edit import Change, Note, Positions, apply_changes

_SKIPPED = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE}


def _session_owner(node: ast.AST) -> str | None:
    """Return ``"stx"``/``"scitex"``, ``""`` for a bare ``@session``, or None."""
    for item in node.decorator_list:
        if (
            isinstance(item, ast.Attribute)
            and item.attr == "session"
            and isinstance(item.value, ast.Name)
            and item.value.id in ("stx", "scitex")
        ):
            return item.value.id
        if isinstance(item, ast.Name) and item.id == "session":
            return ""
    return None


def _imported_name(tree: ast.Module) -> str:
    """Return the name under which the file imports scitex, or ``""``."""
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                if alias.name == "scitex" and alias.asname in (None, "stx"):
                    return alias.asname or "scitex"
    return ""


def _parameters(args: ast.arguments) -> list[tuple[ast.arg, ast.expr | None]]:
    plain = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(plain) - len(args.defaults)) + list(args.defaults)
    return list(zip(plain, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults))


def _session_functions(tree: ast.Module) -> list[tuple[int, ast.AST, str]]:
    """Return ``(index in ast.walk, function, name to take INJECTED from)``."""
    return [
        (index, node, owner or _imported_name(tree))
        for index, node in enumerate(ast.walk(tree))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (owner := _session_owner(node)) is not None
    ]


def _normalize_changes(tree: ast.Module, at: Positions, wanted: list) -> list[Change]:
    """``stx.INJECTED`` -> ``stx.session.INJECTED``."""
    changes = []
    order = {id(node): index for index, node in enumerate(ast.walk(tree))}
    for _, function, _ in _session_functions(tree):
        for arg, default in _parameters(function.args):
            if (
                arg.arg in wanted
                and isinstance(default, ast.Attribute)
                and default.attr == "INJECTED"
                and isinstance(default.value, ast.Name)
                and default.value.id in ("stx", "scitex")
            ):
                owner = default.value.id

                def mutate(nodes, index=order[id(default)], owner=owner):
                    nodes[index].value = ast.parse(f"{owner}.session").body[0].value

                edit = (*at.span(default), f"{owner}.session.INJECTED")
                changes.append(Change(arg.lineno, arg.arg, [edit], mutate))
    return changes


def _step(token: tokenize.TokenInfo) -> int:
    if token.type != tokenize.OP:
        return 0
    return (token.string in ("(", "[", "{")) - (token.string in (")", "]", "}"))


def _signature_tokens(source: str, node: ast.AST) -> list[tokenize.TokenInfo]:
    """Return the tokens of the parameter list, both parentheses included."""
    depth, inside, seen_def = 0, [], False
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.start[0] < node.lineno:
            continue
        seen_def = seen_def or token.string == "def"
        if not seen_def:
            continue
        if inside or (depth == 0 and token.string == "("):
            inside.append(token)
        depth += _step(token)
        if inside and depth == 0:
            return inside
    raise ValueError("no parameter list found")


def _insert_edits(source: str, node: ast.AST, new: list[str]) -> list:
    """Return the edits that put the ``new`` parameters into the signature."""
    at = Positions(source)
    tokens = _signature_tokens(source, node)
    code = [token for token in tokens if token.type not in _SKIPPED]

    def index(position: tuple[int, int]) -> int:
        return at.starts[position[0] - 1] + position[1]

    def indent_of(row: int) -> str:
        line = source[at.starts[row - 1] : at.starts[row] - 1]
        return line[: len(line) - len(line.lstrip())]

    def starts_line(token: tokenize.TokenInfo) -> bool:
        return not source[at.starts[token.start[0] - 1] : index(token.start)].strip()

    depth, commas, stars = 0, [], None
    for before, token in zip(code, code[1:]):
        depth += _step(before)
        if depth == 1 and token.string == ",":
            commas.append(token)
        if token.string == "**" and depth == 1 and before.string in ("(", ","):
            stars = token
    first, last, close = code[0], code[-2], code[-1]
    outer = indent_of(node.lineno)
    inner = outer + "    "

    if first.start[0] == close.start[0]:  # one line: one parameter per line now
        cuts = [index(first.end), *(index(token.end) for token in commas)]
        ends = [*(index(token.start) for token in commas), index(close.start)]
        parts = [source[a:b].strip() for a, b in zip(cuts, ends)]
        parts = [part for part in parts if part]
        place = len(parts) - 1 if stars else len(parts)
        parts[place:place] = new
        text = "".join(f"\n{inner}{part}," for part in parts)
        return [(index(first.end), index(close.start), f"{text}\n{outer}")]

    if stars:
        if starts_line(stars):
            inner = indent_of(stars.start[0])
            text = "".join(f"{part},\n{inner}" for part in new)
        else:
            text = "".join(f"{part}, " for part in new)
        return [(index(stars.start), index(stars.start), text)]

    edits = []
    if last is not first:
        if starts_line(last) or starts_line(code[1]):
            inner = indent_of(code[1].start[0])
        if last.string != ",":
            edits.append((index(last.end), index(last.end), ","))
    lines = "".join(f"{inner}{part},\n" for part in new)
    if starts_line(close):
        start = at.starts[close.start[0] - 1]
        edits.append((start, start, lines))
    else:
        start = index(close.start)
        edits.append((start, start, f"\n{lines}{outer}"))
    return edits


def _missing_change(
    source: str, index: int, node: ast.AST, owner: str, missing: list[str]
) -> Change:
    value = f"{owner}.session.INJECTED"

    def mutate(nodes: list) -> None:
        args = nodes[index].args
        after_star = bool(args.vararg or args.kwonlyargs)
        for name in missing:
            default = ast.parse(value).body[0].value
            (args.kwonlyargs if after_star else args.args).append(ast.arg(name))
            (args.kw_defaults if after_star else args.defaults).append(default)

    edits = _insert_edits(source, node, [f"{name}={value}" for name in missing])
    return Change(node.lineno, f"parameters of {node.name}", edits, mutate)


def fix_session(source: str, wanted: list[str]) -> tuple[str, list[Note]]:
    """Return the fixed text and the functions that stay as they are."""
    tree = ast.parse(source)
    text, notes = apply_changes(
        source, _normalize_changes(tree, Positions(source), wanted)
    )
    changes = []
    for index, node, owner in _session_functions(ast.parse(text)):
        args = node.args
        names = {arg.arg for arg, _ in _parameters(args)}
        names |= {arg.arg for arg in (args.vararg, args.kwarg) if arg}
        missing = [name for name in wanted if name not in names]
        if not missing:
            continue
        if not owner:
            reason = "the file has no `import scitex as stx` to take INJECTED from"
            notes.append((node.lineno, f"parameters of {node.name}: {reason}"))
            continue
        changes.append(_missing_change(text, index, node, owner, missing))
    text, refused = apply_changes(text, changes)
    return text, notes + refused


# EOF
