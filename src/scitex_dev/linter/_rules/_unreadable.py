"""STX-U001 — a file the linter could not read as Python.

No rule can look inside such a file. Without this finding it was counted
among the clean ones.
"""

from ._base import Rule

U001 = Rule(
    id="STX-U001",
    severity="error",
    category="unreadable",
    message="Not checked: this is not valid Python here",
    suggestion=(
        "Repair the syntax, or exclude the file (`exclude_dirs`) when it is a\n"
        "template or an example that is not meant to run."
    ),
)

__all__ = ["U001"]
