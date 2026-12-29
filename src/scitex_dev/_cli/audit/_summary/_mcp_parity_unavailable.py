"""§6: public names that exist but are not usable in this environment.

A package may bind a public name to ``None`` when an optional dependency is
not installed, or fail when the name is read. The function is part of the API,
but this environment cannot show it. So a tool of that name is neither covered nor an orphan: it is
unchecked, and the audit says so in a note instead of a finding.

A name that the package does not have at all is not affected.
"""

from __future__ import annotations

import inspect

from ...._core.load_members import import_or_none, load_members
from ._mcp_names import _import_name
from ._mcp_parity_match import _tool_matches_api

__all__ = ["format_unchecked_notice", "unavailable_api_names", "unchecked_tools"]


def _public_names(module, *, need_all: bool) -> list[str]:
    names = getattr(module, "__all__", None)
    if names is None:
        names = [] if need_all else [n for n in dir(module) if not n.startswith("_")]
    return [n for n in names if isinstance(n, str)]


def unavailable_api_names(package: str) -> set[str]:
    """Public names of `package` that are ``None`` or cannot be loaded here.

    Walks the same two layouts as ``_python_api_names``: flat names, and the
    names of a public submodule with ``__all__`` as ``<noun>_<verb>``. A name in
    ``__all__`` that the package does not have is not in the result.
    """
    import_name = _import_name(package)
    module = import_or_none(import_name)
    if module is None:
        return set()
    flat = _public_names(module, need_all=False)
    members, left_out = load_members(module, flat, package=import_name)
    out = _existing(left_out) | {n for n, v in members.items() if v is None}
    for noun, value in members.items():
        if not inspect.ismodule(value):
            continue
        verbs = _public_names(value, need_all=True)
        subs, sub_left_out = load_members(value, verbs, package=import_name)
        missing = _existing(sub_left_out) | {n for n, v in subs.items() if v is None}
        out |= {f"{noun}_{verb.rstrip('_')}" for verb in missing}
    return out


def _existing(left_out: dict[str, str]) -> set[str]:
    """The names that failed to load, without those that simply do not exist."""
    return {n for n, why in left_out.items() if not why.startswith("AttributeError")}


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
        f"INFO: audit [unchecked] {package}: §6 "
        f"could not check {len(tools)} MCP tool(s), "
        "because the Python API of that name is None or does not load here, as "
        f"for a missing optional dependency: {sorted(tools)}. Install the extras of the "
        "package to check them"
    )


# EOF
