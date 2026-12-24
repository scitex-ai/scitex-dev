"""§6: public names that exist but are ``None`` in this environment.

A package may bind a public name to ``None`` when an optional dependency is
not installed. The function is part of the API, but this environment cannot
show it. So a tool of that name is neither covered nor an orphan: it is
unchecked, and the audit says so in a note instead of a finding.

A name that the package does not have at all is not affected.
"""

from __future__ import annotations

import importlib
import inspect

from ._mcp_names import _import_name
from ._mcp_parity_match import _tool_matches_api

__all__ = ["format_unchecked_notice", "unavailable_api_names", "unchecked_tools"]

_ABSENT = object()


def _public_names(module, *, need_all: bool) -> list[str]:
    names = getattr(module, "__all__", None)
    if names is None:
        names = [] if need_all else [n for n in dir(module) if not n.startswith("_")]
    return [n for n in names if isinstance(n, str)]


def unavailable_api_names(package: str) -> set[str]:
    """Public names of `package` that exist and are ``None``.

    Walks the same two layouts as ``_python_api_names``: flat names, and the
    names of a public submodule with ``__all__`` as ``<noun>_<verb>``.
    """
    try:
        module = importlib.import_module(_import_name(package))
    except Exception:
        return set()
    out: set[str] = set()
    for name in _public_names(module, need_all=False):
        value = getattr(module, name, _ABSENT)
        if value is None:
            out.add(name)
        elif inspect.ismodule(value):
            out.update(
                f"{name}_{sub.rstrip('_')}"
                for sub in _public_names(value, need_all=True)
                if getattr(value, sub, _ABSENT) is None
            )
    return out


def unchecked_tools(
    tools: set[str], py_apis: set[str], unavailable: set[str]
) -> set[str]:
    """The tools that only an unavailable name could cover."""
    return {
        tool
        for tool in tools
        if any(_tool_matches_api(tool, api) for api in unavailable)
        and not any(_tool_matches_api(tool, api) for api in py_apis)
    }


def format_unchecked_notice(package: str, tools: set[str]) -> str:
    """One visible line: what was not checked, and how to check it."""
    return (
        f"  [unchecked] {package}: §6 could not check {len(tools)} MCP tool(s), "
        "because the Python API of that name is None here, as for a missing "
        f"optional dependency: {sorted(tools)}. Install the extras of the "
        "package to check them"
    )


# EOF
