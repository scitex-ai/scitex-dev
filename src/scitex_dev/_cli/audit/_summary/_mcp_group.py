"""§14 — the `mcp` group of a package has the command `install`.

Doctrine: ``_skills/general/03_interface/03_mcp/04_required-subcommands.md``.
`install` replaced `show-installation`. `audit-mcp-tools --behavioral` starts
the command and fails without it; this rule reads the command tree, so every
`audit-cli` run says it, as a warning.
"""

from __future__ import annotations

import click

__all__ = ["check_mcp_command_group"]


def check_mcp_command_group(root: click.BaseCommand, package: str, out: list) -> None:
    """§14 — a visible top-level `mcp` group without a visible `install`."""
    from ._audit import Violation

    if not isinstance(root, click.Group):
        return
    group = root.commands.get("mcp")
    if not isinstance(group, click.Group) or group.hidden:
        return
    install = group.commands.get("install")
    if install is not None and not install.hidden:
        return
    old = group.commands.get("show-installation")
    remedy = (
        "rename `show-installation` and keep the old name as a hidden alias"
        if old is not None and not old.hidden
        else "add it: it shows the setup and can merge it into a client config"
    )
    out.append(
        Violation(
            f"{package} mcp",
            "§14",
            f"the `mcp` group has no `install` command — {remedy} "
            "(doctrine 04_required-subcommands.md).",
        )
    )


# EOF
