"""How the umbrella ``scitex`` registers the MCP tools of its packages.

The umbrella builds one server in ``scitex/_mcp/``. A loop over the ecosystem
registry imports the FastMCP server of every package and mounts it with
``safe_mount``. The loop knows a server only where these two constants of
``scitex/_mcp/__init__.py`` say to look::

    _MCP_PATH_CANDIDATES = ("_mcp_server", "mcp_server", "_mcp.server", ...)
    _MCP_ATTR_CANDIDATES = ("mcp", "server", "app")

Up to scitex 2.30.1 each package had a file of its own instead,
``scitex/_mcp_tools/<pkg>.py``. The audit went on importing that folder after
it was gone, and so checked nothing without a word. That is why
:func:`read_umbrella` raises :class:`UmbrellaNotReadable`, with the reason,
whenever it cannot look: the audit prints the reason.

The files are read as text. Importing them would load the environment files
of the user and every installed package.
"""

from __future__ import annotations

import ast
import importlib.util
from dataclasses import dataclass
from pathlib import Path

#: The folder, inside the umbrella package, that registers the tools.
REGISTRATION_DIR = "_mcp"

#: The one file that may call ``FastMCP.mount``: it defines ``safe_mount``.
_SHIM = "_compat.py"

#: Every hand-written tool of the umbrella imports its result helpers from
#: scitex-dev, so an import of scitex_dev does not say whose tool it is.
_HELPER_PACKAGE = "scitex_dev"


class UmbrellaNotReadable(Exception):
    """The umbrella cannot be checked here; the message says why."""


@dataclass(frozen=True)
class UmbrellaMcp:
    """What the installed umbrella says about registering MCP servers."""

    #: file name -> syntax tree, for each file of ``scitex/_mcp/``.
    trees: dict[str, ast.Module]
    #: submodules in which the umbrella looks for the server of a package.
    paths: tuple[str, ...]
    #: names under which it looks for the server in such a submodule.
    attributes: tuple[str, ...]

    def direct_mounts(self) -> list[str]:
        """``file:line`` of each ``x.mount(...)`` outside the shim."""
        return [
            f"{name}:{node.lineno}"
            for name, tree in sorted(self.trees.items())
            if name != _SHIM
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "mount"
        ]

    def hand_wrapped(self, import_name: str) -> list[str]:
        """Tools the umbrella writes by hand around ``import_name``."""
        if import_name == _HELPER_PACKAGE:
            return []
        return [
            node.name
            for _, tree in sorted(self.trees.items())
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(_is_tool_decorator(d) for d in node.decorator_list)
            and _imports_from(node, import_name)
        ]


def _is_tool_decorator(node: ast.expr) -> bool:
    """``@mcp.tool`` and ``@mcp.tool(...)``."""
    if isinstance(node, ast.Call):
        node = node.func
    return isinstance(node, ast.Attribute) and node.attr == "tool"


def _imports_from(function: ast.AST, import_name: str) -> bool:
    modules: list[str] = []
    for node in ast.walk(function):
        if isinstance(node, ast.ImportFrom) and not node.level:
            modules.append(node.module or "")
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
    return any(f"{m}.".startswith(f"{import_name}.") for m in modules)


def _constant(tree: ast.Module, name: str) -> tuple[str, ...] | None:
    """The tuple of strings assigned to ``name`` at module level, or None."""
    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.Assign):
            targets = node.targets
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                return None
            return tuple(value) if isinstance(value, (tuple, list)) else None
    return None


def _installed_umbrella() -> Path:
    """Folder of the installed ``scitex`` package, found without importing it."""
    try:
        spec = importlib.util.find_spec("scitex")
    except (ImportError, ValueError):
        spec = None
    locations = list(spec.submodule_search_locations or ()) if spec else []
    if not locations:
        raise UmbrellaNotReadable("the package `scitex` is not installed here")
    for location in locations:
        if (Path(location) / REGISTRATION_DIR / "__init__.py").is_file():
            return Path(location)
    return Path(locations[0])


def read_umbrella(package_dir: Path | None = None) -> UmbrellaMcp:
    """Read ``scitex/_mcp/`` below ``package_dir`` (default: as installed).

    Raises :class:`UmbrellaNotReadable` when there is nothing to check against.
    """
    root = _installed_umbrella() if package_dir is None else package_dir
    folder = root / REGISTRATION_DIR
    if not (folder / "__init__.py").is_file():
        raise UmbrellaNotReadable(
            f"the installed `scitex` has no `{REGISTRATION_DIR}/__init__.py`, "
            "where it registers its MCP tools"
        )
    trees = {}
    for path in sorted(folder.glob("*.py")):
        try:
            trees[path.name] = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError) as error:
            raise UmbrellaNotReadable(
                f"`scitex/{REGISTRATION_DIR}/{path.name}` cannot be read: {error}"
            ) from error
    loop = trees["__init__.py"]
    paths = _constant(loop, "_MCP_PATH_CANDIDATES")
    attributes = _constant(loop, "_MCP_ATTR_CANDIDATES")
    if not paths or not attributes:
        raise UmbrellaNotReadable(
            f"`scitex/{REGISTRATION_DIR}/__init__.py` no longer says in "
            "_MCP_PATH_CANDIDATES and _MCP_ATTR_CANDIDATES where it looks"
        )
    return UmbrellaMcp(trees=trees, paths=paths, attributes=attributes)


__all__ = ["REGISTRATION_DIR", "UmbrellaMcp", "UmbrellaNotReadable", "read_umbrella"]
