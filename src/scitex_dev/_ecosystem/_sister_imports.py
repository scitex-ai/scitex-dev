"""List the imports of sister packages in a source tree, without running it.

A *sister* is another SciTeX package: every import name of the ecosystem
registry, and every top-level name `scitex` or `scitex_*`. Found are

- ``import x.y`` and ``from x import y``, at any depth: imports inside a
  function or a ``try`` are the ones that fail unseen;
- module names given as text to ``try_import_optional`` (with its ``attr``),
  ``import_module`` and ``__import__``.

Imports of the package's own modules, relative ones too, are listed only
when asked for (``own_too``).
"""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass, field
from pathlib import Path

#: Calls whose first argument is the name of a module.
_IMPORT_CALLS = frozenset({"try_import_optional", "import_module", "__import__"})

#: What a handler must catch to make a second import a replacement.
_IMPORT_ERRORS = frozenset(
    {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}
)


@dataclass(frozen=True)
class SisterImport:
    """One import: ``module``, and ``name`` when a name is taken from it."""

    module: str
    name: str | None
    where: str
    #: Imports of the same name from the same sister, tried when this one
    #: fails (or tried first): two versions of the sister are supported.
    replacements: tuple[str, ...] = ()
    #: The module is one of the repository's own packages.
    own: bool = False

    @property
    def key(self) -> str:
        return f"{self.module}:{self.name}" if self.name else self.module

    @property
    def root(self) -> str:
        return self.module.split(".", 1)[0]


@dataclass
class SisterImports:
    """All imports found, and the files that could not be read."""

    found: list[SisterImport] = field(default_factory=list)
    unread: dict[str, str] = field(default_factory=dict)


def _registered_names() -> frozenset[str]:
    from ._core import ECOSYSTEM

    return frozenset(
        info.get("import_name") or dist.replace("-", "_")
        for dist, info in ECOSYSTEM.items()
    )


def is_sister(root: str, registered: frozenset[str] | None = None) -> bool:
    """Whether the top-level import name ``root`` is a SciTeX package."""
    if root == "scitex" or root.startswith("scitex_"):
        return True
    return root in (_registered_names() if registered is None else registered)


def _text(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _imports_of_call(node: ast.Call) -> tuple[str, str | None] | None:
    called = getattr(node.func, "attr", getattr(node.func, "id", None))
    if called not in _IMPORT_CALLS or not node.args:
        return None
    module = _text(node.args[0])
    if not module or module.startswith("."):
        return None
    name = None
    if called == "try_import_optional":
        # Only here is a second argument a name of the module.
        # `import_module` takes a package there, `__import__` the globals.
        keywords = {k.arg: k.value for k in node.keywords}
        name = _text(node.args[1] if len(node.args) > 1 else keywords.get("attr"))
    return module, name


def _targets(node: ast.AST, package: tuple[str, ...]):
    """Yield ``(module, name, bound name)`` for one import node.

    ``package`` is the one the file is in: relative imports start there.
    """
    if isinstance(node, ast.Import):
        for alias in node.names:
            yield alias.name, None, alias.asname or alias.name
    elif isinstance(node, ast.ImportFrom):
        if node.level > len(package):
            return
        base = package[: len(package) - node.level + 1] if node.level else ()
        module = ".".join([*base, *filter(None, [node.module])])
        for alias in node.names:
            name = None if alias.name == "*" else alias.name
            yield module, name, alias.asname or alias.name
    elif isinstance(node, ast.Call):
        found = _imports_of_call(node)
        if found:
            yield (*found, None)


def _catches_import_errors(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(
        getattr(t, "attr", getattr(t, "id", "")) in _IMPORT_ERRORS for t in types
    )


def _bound_in(
    body: list[ast.stmt], package: tuple[str, ...]
) -> dict[tuple[str, str], set[str]]:
    """``{(sister, bound name): {import key}}`` for the imports in ``body``."""
    bound: dict[tuple[str, str], set[str]] = {}
    for statement in body:
        for node in ast.walk(statement):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for module, name, local in _targets(node, package):
                key = f"{module}:{name}" if name else module
                bound.setdefault((module.split(".", 1)[0], local), set()).add(key)
    return bound


def _replacements(
    tree: ast.AST, package: tuple[str, ...]
) -> dict[tuple[int, str], set[str]]:
    """Per import (line, key): what the other side of its ``try`` imports.

    Only the same name from the SAME sister counts. A local stand-in
    (``from ._noop import notify``) does not: it hides the dead import.
    """
    pairs: dict[tuple[int, str], set[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        handled = [
            s for h in node.handlers if _catches_import_errors(h) for s in h.body
        ]
        sides = (node.body, handled)
        for side, other in (sides, sides[::-1]):
            offered = _bound_in(other, package)
            for inner in (n for s in side for n in ast.walk(s)):
                if not isinstance(inner, (ast.Import, ast.ImportFrom)):
                    continue
                for module, name, local in _targets(inner, package):
                    key = f"{module}:{name}" if name else module
                    others = offered.get((module.split(".", 1)[0], local), set())
                    if others - {key}:
                        pairs.setdefault((inner.lineno, key), set()).update(
                            others - {key}
                        )
    return pairs


def imports_of_sisters(repo: Path, *, own_too: bool = False) -> SisterImports:
    """Every import of a sister package in ``repo/src``.

    With ``own_too`` also those of the packages in ``repo/src`` themselves.
    """
    src = Path(repo) / "src"
    own = {p.name for p in src.glob("*") if p.is_dir()} | {
        p.stem for p in src.glob("*.py")
    }
    registered = _registered_names()
    result = SisterImports()
    for path in sorted(src.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(repo).as_posix()
        try:
            with warnings.catch_warnings():
                # An invalid escape in the source is not our subject.
                warnings.simplefilter("ignore")
                tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError) as e:
            result.unread[rel] = f"could not be read: {type(e).__name__}: {e}"
            continue
        package = path.relative_to(src).parts[:-1]
        replacements = _replacements(tree, package)
        for node in ast.walk(tree):
            for module, name, _ in _targets(node, package):
                root = module.split(".", 1)[0]
                if root in own:
                    if not own_too:
                        continue
                elif not is_sister(root, registered):
                    continue
                key = f"{module}:{name}" if name else module
                others = replacements.get((node.lineno, key), set())
                result.found.append(
                    SisterImport(
                        module,
                        name,
                        f"{rel}:{node.lineno}",
                        tuple(sorted(others)),
                        own=root in own,
                    )
                )
    return result


# EOF
