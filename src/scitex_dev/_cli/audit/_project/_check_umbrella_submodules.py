"""PS-238 — a leaf package imports ``scitex.<x>`` where PA-304 does not look.

PA-304 reports umbrella imports that run when a leaf package is loaded. It
leaves out what runs later: an import inside a function, and a module name
given as text to ``try_import_optional`` or ``import_module``. Those are the
ones that break unseen. ``scitex-session`` imported ``scitex.utils._notify``
inside a ``try``; the module moved, the error was caught, and a notice the
user had asked for was never sent.

A leaf cannot test such an import either: the umbrella is not among its
dependencies (PS-139), so in its own CI there is nothing to import from.

Flagged in ``src/`` of every package except the umbrella:

- ``import scitex.x``, ``from scitex.x import y``, ``from scitex import x``;
- ``try_import_optional("scitex.x")`` and the like.

Not flagged: a bare ``import scitex`` and ``from scitex import __version__``
(they name no part of it), examples and demos (user code writes
``import scitex as stx``), and lines PA-304 already reports.

Severity
--------

Warning since 2026-12-24. It becomes an error in the release after the first
one that has this rule; then change ``"W"`` below to ``"E"``.
"""

from __future__ import annotations

from pathlib import Path

from ._check_umbrella_dep_and_integration import _is_umbrella, _own_import_name

_CODE = "PS-238"


def _names_a_part(module: str, name: str | None) -> bool:
    if module.startswith("scitex."):
        return True
    return module == "scitex" and bool(name) and not name.startswith("__")


def _reported_by_pa304(repo: Path, distribution: str) -> set[str]:
    """``src/...py:line`` of every import PA-304 reports."""
    from .._api._checks._umbrella import _audit_umbrella_imports

    own = _own_import_name(repo)
    found = _audit_umbrella_imports(
        repo / "src" / own / "__init__.py", distribution, own
    )
    return {"src/" + v.where.split(": ", 1)[1] for v in found}


def check_ps238_umbrella_submodules(
    repo: Path, distribution: str, violation_cls: type, out: list
) -> None:
    """Append one PS-238 finding per line of a leaf that names ``scitex.<x>``."""
    if _is_umbrella(repo) or not (repo / "src").is_dir():
        return
    from ...._ecosystem._sister_imports import imports_of_sisters
    from .._api._checks._umbrella import is_user_code_or_build
    from .._config import load_config

    from ._exemption_config_errors import report_exemption_config_errors

    imports = [
        i for i in imports_of_sisters(repo).found if _names_a_part(i.module, i.name)
    ]
    if not imports:
        return
    config = load_config(repo)
    report_exemption_config_errors(
        repo,
        config,
        _CODE,
        lambda where, detail: out.append(
            violation_cls(_CODE, where, detail, severity_override="E")
        ),
    )
    reported = _reported_by_pa304(repo, distribution)
    for item in imports:
        path, line = item.where.rsplit(":", 1)
        if (
            item.where in reported
            or is_user_code_or_build(Path(path))
            or config.exemption_for(_CODE, path, int(line))
        ):
            continue
        reported.add(item.where)  # one finding per line
        out.append(
            violation_cls(
                _CODE,
                f"{repo / path}:{line}",
                (
                    f"`{item.key}` is a part of the umbrella `scitex`. Import "
                    "the package that owns it (`scitex.io` is `scitex_io`). A "
                    "leaf does not depend on the umbrella, so no test notices "
                    "when this import stops working. Warning since 2026-12-24, "
                    "an error one release later."
                ),
            )
        )


# (code, section, message, severity, slug), merged by `_rules/__init__.py`.
UMBRELLA_SUBMODULE_RULES: list[tuple[str, str, str, str, str]] = [
    (
        _CODE,
        "§3",
        (
            "a leaf package imports a part of the umbrella (`scitex.<x>`) inside "
            "a function or by a module name given as text. Import the package "
            "that owns it (`scitex_<x>`). Module-level imports are PA-304. "
            "Warning since 2026-12-24; it becomes an error one release later."
        ),
        "W",
        "leaf-imports-umbrella-part",
    ),
]


# EOF
