"""§1 — does the umbrella mount the MCP server of a package, and how?

Extracted from `_mcp_audit.py` to keep the orchestrator under the
per-file line budget. Mirrors the existing §6 (`_mcp_parity.py`) and §2/§5
(`_mcp_tool_naming.py`) splits.

What lives here:
- ``_resolve_mcp_server(package)`` — locate the standalone `FastMCP`
  instance for a package.
- ``_check_bridge_pattern(package, out, ...)`` — the §1 audit rule. It returns
  the reason when the umbrella could not be checked. How the umbrella is read
  is in ``_mcp_umbrella``.
- ``BRIDGE_OWNER`` / ``bridge_violation(...)`` — who the finding is ABOUT.

Re-exported from `_mcp_audit` so existing call sites and test imports
keep working.

WHOSE DEFECT IS A FINDING ABOUT THE UMBRELLA?
---------------------------------------------
Every file this rule reads is in ``scitex/_mcp/``, which ships in the
UMBRELLA distribution — never in the audited package's repository. Until
2026-08-30 the finding was nonetheless emitted against the audited package,
at ``§1``/error, inside that package's REQUIRED merge gate, although the
package has no such file and does not depend on the umbrella.

THE CONTROL THAT PROVES IT IS NOT A PROPERTY OF THE AUDITED PACKAGE:
scitex-io PR #167 resolved no ``scitex==`` at all and its CI headline
showed NO §1. Same repository, same rule, same code — the finding appeared
or vanished purely on whether the umbrella happened to be installed in
that job. A verdict that flips on an unrelated third party's presence
is a fact about the environment, not about the package being graded.

The fix follows the grain the severity registry already has for §10/§10w
— a rule id is the ONLY carrier of severity, so a finding that must be
non-gating needs its own id:

* ``§1``  — the audited package OWNS the code (it *is* the umbrella).
            error-tier, gating, as before.
* ``§1u`` — a finding from somebody else's audit that depends on which
            umbrella is installed there. Warn-tier. Where the umbrella wraps
            or mounts wrongly, ``Violation.command`` names ``scitex``. Where
            the umbrella does not find the server of the package, it names
            the package, which can export its server where it is looked for.

WHAT THIS DOES NOT YET GIVE YOU: ``_mcp_audit._MCP_AUDIT_SKIP_PACKAGES``
contains ``scitex``, so ``audit-mcp-tools`` returns ``skip-not-standalone``
for the umbrella before any rule runs. The owner branch (§1) grades correctly
when it is entered; nothing enters it today.
"""

from __future__ import annotations

import importlib
import importlib.util

from ._audit import Violation
from ._mcp_names import _import_name
from ._severity import severity_of
from ._mcp_umbrella import REGISTRATION_DIR, UmbrellaNotReadable, read_umbrella

#: Where the audit looks for the server of a package, in this order.
_FIRST_PATHS = (
    "_mcp_server",
    "mcp_server",
    "_mcp.server",  # scitex-io shape
    "mcp.server",
    "_mcp",
    "mcp",
)
#: Added 2026-12-25; the umbrella looks here too. For a server that is only
#: here every error is a warning, see ``as_warnings_in_recent_places``.
_RECENT_PATHS = ("_server", "_mcp._server")
_AUDITED_PATHS = _FIRST_PATHS + _RECENT_PATHS
_AUDITED_ATTRIBUTES = ("mcp", "server", "app")


def _is_absent(error: BaseException, module: str) -> bool:
    """Whether ``error`` says that ``module`` itself, or a parent, is not there."""
    missing = getattr(error, "name", None)
    return (
        isinstance(error, ModuleNotFoundError)
        and bool(missing)
        and f"{module}.".startswith(f"{missing}.")
    )


def _resolve_mcp_server(
    package: str,
    paths=_AUDITED_PATHS,
    attributes=_AUDITED_ATTRIBUTES,
    broken: dict[str, str] | None = None,
):
    """Locate a `FastMCP` instance for `package`.

    Check legacy server modules, nested server modules and then MCP package
    exports. Accept only an exported FastMCP instance, including lazy exports;
    return None when no supported module exposes one. ``paths`` and
    ``attributes`` ask the same question with the places of the umbrella.
    ``broken`` collects ``{module: error}`` for each module that is there and
    does not load, or does not hand out its server.
    """
    broken = {} if broken is None else broken
    try:
        from fastmcp import FastMCP  # local import to keep the module light
    except ImportError:
        return None

    import_name = _import_name(package)
    for submodule in paths:
        module = f"{import_name}.{submodule}"
        try:
            mod = importlib.import_module(module)
        except BaseException as error:
            # `BaseException` (not just `Exception`) — some packages call
            # `sys.exit(1)` at module-import time when their preconditions
            # fail (e.g. scitex-orochi when telegram-bot env vars are unset).
            # SystemExit derives from BaseException, so a plain `except Exception`
            # would let it propagate and kill the audit run.
            if not _is_absent(error, module):
                broken[module] = _one_line(error)
            continue
        for attr in attributes:
            try:
                obj = getattr(mod, attr, None)
            except (ImportError, SystemExit) as error:
                # Lazy exports can enforce optional dependencies at access time.
                broken[module] = _one_line(error)
                continue
            if isinstance(obj, FastMCP):
                return obj
    return None


def missing_sdk(sdk: str = "fastmcp") -> str | None:
    """Why no server can be found here at all, or None when one could be."""
    if importlib.util.find_spec(sdk) is None:
        return f"every MCP rule: the package `{sdk}` is not installed here"
    return None


def _one_line(error: BaseException) -> str:
    return f"{type(error).__name__}: {' '.join(str(error).split())}"[:200]


def broken_modules(broken: dict[str, str]) -> str | None:
    """Why "no server" cannot be said for a package with ``broken`` modules."""
    if not broken:
        return None
    each = "; ".join(f"`{module}` ({error})" for module, error in broken.items())
    return f"every MCP rule: no server was found, but this does not load: {each}"


def as_warnings_in_recent_places(
    package: str, findings: list[Violation]
) -> list[Violation]:
    """Errors of a server that this audit looks at only recently, as warnings.

    Its package passed until now because nobody looked. Each error becomes the
    warn-tier sibling of its rule (§6 -> §6w), with what to do about it.
    """
    if _resolve_mcp_server(package, _FIRST_PATHS) is not None:
        return findings
    out: list[Violation] = []
    for item in findings:
        if severity_of(item) == "error":
            text = item.message
            if item.rule == "§6":
                text += (
                    " To do: give each one its partner, or list the tools that are "
                    "meant in `[tool.scitex_dev] mcp_tools_allowlist`."
                )
            text += (
                f" Done when `scitex-dev ecosystem audit-mcp-tools {package}` no "
                f"longer shows {item.rule}w. A warning, because the audit looks "
                f"for a server in {' and '.join(_RECENT_PATHS)} only since "
                "2026-12-25."
            )
            item = Violation(item.command, f"{item.rule}w", text)
        out.append(item)
    return out


#: The distribution that SHIPS every file of `scitex/_mcp/`.
BRIDGE_OWNER = "scitex"

#: Warn-tier sibling of §1, for a finding raised during SOMEONE ELSE'S
#: audit. Same shape as §10w next to §10: severity is rule-keyed,
#: never per-finding, so "the same defect, but not gating for this
#: subject" can only be expressed as a second rule id.
BRIDGE_RULE_OWNED = "§1"
BRIDGE_RULE_THIRD_PARTY = "§1u"


def bridge_violation(package: str, defect: str, *, remedy: str) -> Violation:
    """One finding about the code of the umbrella, attributed to its owner.

    ``package`` is the package being AUDITED; the returned violation's
    ``command`` is the package that OWNS the code. Those are the same
    thing only when the umbrella audits itself — in every other run the
    audited package is a bystander beside an installed umbrella, and
    naming it as the subject is how a third party's defect ended up
    inside its required merge gate.

    Returns an error-tier ``§1`` for the owner and a warn-tier ``§1u``
    for everyone else. The finding is never dropped, filtered or
    silenced in either case: it prints, it is counted in the warning
    tally, and it carries the owner's name and the remedy. Only the
    blame moves.
    """
    if package == BRIDGE_OWNER:
        return Violation(package, BRIDGE_RULE_OWNED, f"{defect} — {remedy}")
    return Violation(
        BRIDGE_OWNER,
        BRIDGE_RULE_THIRD_PARTY,
        f"{defect} — {remedy}. This file ships in `{BRIDGE_OWNER}`, not in "
        f"`{package}`; it surfaced here only because `{package}`'s audit "
        f"read the installed umbrella. Fix it in the `{BRIDGE_OWNER}` "
        f"repository — `{package}` cannot: the file is not in its tree and "
        "it does not depend on the umbrella. Warn-tier for that reason: a "
        "package must not be gated on a file it does not ship.",
    )


def _check_bridge_pattern(
    package: str,
    out: list[Violation],
    *,
    read_installed_umbrella=None,
    resolve_mcp_server=None,
) -> str | None:
    """§1 — the umbrella mounts the server of ``package`` with `safe_mount`.

    Three findings: a direct ``mcp.mount(...)`` in the umbrella, tools of the
    package written by hand in the umbrella although the package has a server
    that could be mounted, and a server that the umbrella does not find.

    Returns None when the umbrella was checked, else the reason why not. The
    caller must show the reason: a check that did not run is not a pass.

    The optional ``read_installed_umbrella`` / ``resolve_mcp_server`` callables
    let tests inject fakes without monkey-patching the module.
    """
    if read_installed_umbrella is None:
        read_installed_umbrella = read_umbrella
    if resolve_mcp_server is None:
        resolve_mcp_server = _resolve_mcp_server
    try:
        umbrella = read_installed_umbrella()
    except UmbrellaNotReadable as error:
        return str(error)

    where = f"scitex/{REGISTRATION_DIR}"
    mounts = umbrella.direct_mounts()
    if mounts:
        out.append(
            bridge_violation(
                package,
                f"the umbrella calls `.mount(...)` directly (`{where}/` "
                f"{', '.join(mounts)})",
                remedy=f"use `safe_mount` from `{where}/_compat.py`, which "
                "works with FastMCP 2.x and 3.x",
            )
        )

    if resolve_mcp_server(package) is None:
        # Nothing the umbrella could mount: writing the tools by hand is the
        # only way then, and there is no server to be found.
        return None

    tools = umbrella.hand_wrapped(_import_name(package))
    if tools:
        out.append(
            bridge_violation(
                package,
                f"the umbrella writes tools of `{package}` by hand in "
                f"`{where}/`: {', '.join(tools)}",
                remedy=f"move them to the server of `{package}`; the loop in "
                f"`{where}/__init__.py` mounts it",
            )
        )

    from ...._ecosystem._core import is_mcp_mountable

    if is_mcp_mountable(package) and (
        resolve_mcp_server(package, umbrella.paths, umbrella.attributes) is None
    ):
        places = ", ".join(f"{_import_name(package)}.{p}" for p in umbrella.paths)
        out.append(
            Violation(
                package,
                BRIDGE_RULE_THIRD_PARTY,
                "the installed umbrella does not find this MCP server, so its "
                f"tools are missing there. It looks for one of the names "
                f"{', '.join(umbrella.attributes)} in {places}. Export the "
                "FastMCP instance in one of these modules",
            )
        )
    return None
