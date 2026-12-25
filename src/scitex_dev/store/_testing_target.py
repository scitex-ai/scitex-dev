#!/usr/bin/env python3
"""Which server a test may write to: decided from the DSN, before connecting.

A test creates and drops schemas, so it may only reach a DISPOSABLE server.
``SCITEX_STORE_DSN`` cannot say that a server is disposable. It names the
store of a deployment, and on such a host every process has it. So tests have
a variable of their own, :data:`TEST_PG_DSN_ENV`: whoever sets it declares
that the server behind it may be written to and thrown away. A CI workflow
sets it next to the service container that it started.

The declaration alone is not enough, because the wrong value can be copied
into it. :func:`refusal_reason` therefore also demands an address on this
machine and refuses the ports of the managed store. It never opens a
connection.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Final

from ._host import DEFAULT_TCP_PORT

__all__ = ["TEST_PG_DSN_ENV", "refusal_reason"]

#: The only variable that hands a server to the tests.
TEST_PG_DSN_ENV: Final[str] = "SCITEX_TEST_PG_DSN"

#: A loopback address is no proof of a disposable server: a pooler, a replica
#: or a user's own local store also listens there. They all use this port; the
#: next one is the server behind the pooler (docs/adr/0013).
_MANAGED_PORTS: Final[frozenset[int]] = frozenset(
    {DEFAULT_TCP_PORT, DEFAULT_TCP_PORT + 1}
)

_LOOPBACK: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})

#: libpq takes these from the environment even when the DSN names a host, and
#: they send the connection somewhere else.
_REDIRECTING_VARS: Final[tuple[str, ...]] = ("PGHOSTADDR", "PGSERVICE")


def _is_managed(port: str) -> bool:
    """Whether libpq would connect to a port of the managed store.

    Compared as a number: libpq also accepts ``055432``, ``+55432`` and spaces
    around it. What is no number it refuses itself.
    """
    try:
        return int(port) in _MANAGED_PORTS
    except ValueError:
        return False


def refusal_reason(dsn: str, environ: Mapping[str, str] | None = None) -> str | None:
    """Why tests must not use ``dsn``, or ``None`` when they may.

    The reason never repeats the DSN, because a DSN can hold a password.
    """
    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict

    env = os.environ if environ is None else environ
    try:
        parts = conninfo_to_dict(dsn)
    except ProgrammingError:
        return "it is not a valid PostgreSQL connection string"

    redirecting = [name for name in _REDIRECTING_VARS if env.get(name)]
    if redirecting:
        return f"{' and '.join(redirecting)} would redirect the connection; unset it"
    if parts.get("service"):
        return "it names a service, which hides the server"

    addresses = [
        address
        for key in ("host", "hostaddr")
        if parts.get(key)
        for address in str(parts[key]).split(",")
    ]
    if not addresses:
        return "it does not name its host"
    for address in addresses:
        if address not in _LOOPBACK and not address.startswith("/"):
            if "@" in address:
                return "its password has an '@' that is not percent-encoded as %40"
            return f"host {address!r} is not on this machine"

    ports = str(parts.get("port") or env.get("PGPORT") or "5432").split(",")
    for port in ports:
        if _is_managed(port):
            return f"port {int(port)} belongs to the managed store"
    return None


# EOF
