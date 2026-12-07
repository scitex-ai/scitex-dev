"""Category IC: package icons come from the registry, never from copies.

STX-IC001 flags an ``.svg`` file whose bytes match another package's
registered icon (``scitex_dev.icons``). A vendored copy drifts the moment
the owner updates its icon, and it loses the owner's licence metadata.
The owning package's own files are never flagged.
"""

from ._base import Rule

IC001 = Rule(
    id="STX-IC001",
    severity="error",
    category="icon",
    message=(
        "Vendored copy of another package's icon; read it from the icon "
        "registry instead"
    ),
    suggestion=(
        "Delete the copy and get the file from its owner: "
        "`from scitex_dev import icons; icons.get('<pkg>').path` (Python) or "
        "`scitex-dev ecosystem icons show <pkg> --svg` (shell). A consumer "
        "that cannot depend on the owner at run time can copy the file at "
        "build time into a generated, git-ignored location."
    ),
)

IC002 = Rule(
    id="STX-IC002",
    severity="info",
    category="icon",
    message=(
        "Markdown embeds the retired rectangular SciTeX logo; the ecosystem "
        "uses the round SciTeX icon"
    ),
    suggestion=(
        "Replace the large 'SciTeX for researchers' logo with the round "
        "SciTeX icon. Report-only for now: READMEs are migrated in a "
        "scheduled batch. List them with `scitex-dev ecosystem icons "
        "audit-readmes <paths>`."
    ),
)
