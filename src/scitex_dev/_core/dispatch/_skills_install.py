#!/usr/bin/env python3
"""Install one package's skills into the one-root layout.

Public entry point for a package's own ``<pkg> skills install`` command, so
every package installs into ``~/.scitex/skills/<pkg>/public/<skill>/`` (plus
the ``~/.agents/skills`` hub links, ``~/.claude/skills`` links to the hub and
the one-release ``~/.scitex/dev/skills`` shim) through the same code path as
``scitex-dev skills install --package <pkg>``::

    from scitex_dev.cli import install_package_skills

    raise SystemExit(install_package_skills("scitex-io"))
"""

from __future__ import annotations


def install_package_skills(
    package: str,
    *,
    link: bool = False,
    no_link: bool = False,
    dry_run: bool = False,
    as_json: bool = False,
    harness_links: bool = True,
) -> int:
    """Install ``package``'s skills into ``~/.scitex/skills/<pkg>/public/``.

    Parameters
    ----------
    package : str
        Distribution name, e.g. ``"scitex-io"``.
    link : bool
        Symlink skill files to the editable source (live edits).
    no_link : bool
        Copy even when the package is editable.
    dry_run : bool
        Print the planned installs and links; change nothing.
    as_json : bool
        Emit the ``scitex-skills-layout/1`` JSON report.
    harness_links : bool
        Link each skill into ``~/.agents/skills`` and ``~/.claude/skills``
        (through the hub).

    Returns
    -------
    int
        Process exit code (0 on success).
    """
    # Lazy: the layout installer lives in the CLI tree; importing it eagerly
    # would make every `scitex_dev.cli` import pay for the full command tree.
    from ..._cli.skills._manage._layout_install import run_layout_install

    return run_layout_install(
        package=package,
        source="installed",
        clean=False,
        link=link,
        no_link=no_link,
        dry_run=dry_run,
        as_json=as_json,
        harness_links=harness_links,
    )


__all__ = ["install_package_skills"]
