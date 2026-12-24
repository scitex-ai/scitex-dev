"""Lines a check has to say although it lets the tool call pass.

A finding refuses the call. A notice does not: it goes to stderr, and the hook
command hands it to the client in the way that client can show it.
"""

from __future__ import annotations

import scitex_logging as slogging

_pending: list[str] = []


def notify(line: str) -> None:
    """Write ``line`` to stderr and keep it for the hook command."""
    slogging.getLogger(__name__).error(line)
    _pending.append(line)


def take_notices() -> list[str]:
    """Return the notices since the last call and forget them."""
    lines = list(_pending)
    _pending.clear()
    return lines


__all__ = ["notify", "take_notices"]

# EOF
