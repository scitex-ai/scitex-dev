#!/usr/bin/env python3
"""The one way an address of a database gets into a message or a log.

An address can hold a password, and the address in an error message is often
a damaged one: a wrong scheme, a password with ``@``, ``/`` or ``?`` in it
that was not percent-encoded, or libpq's ``key=value`` form. In a damaged
address nobody can tell where the password ends. So nothing is cut out of the
text here. Only the parts that are known to be harmless (host, port, database)
are taken from it, and only when the whole text has the expected form.
Everything else is replaced by :data:`HIDDEN`.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import parse_qsl, unquote

__all__ = ["HIDDEN", "driver_message", "mask_address"]

#: Shown for a text that may hold a password at an unknown place.
HIDDEN: Final[str] = "<hidden: it may hold a password>"

_HOST = r"(?:\[[0-9A-Fa-f:.]+\]|[\w.%-]+)?(?::\d*)?"

#: ``@`` ends the login, so a second one, or a ``/`` or ``?`` before it, means
#: that the password was not percent-encoded. Such a text must not match.
_URI: Final = re.compile(
    r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://"
    r"(?:(?P<login>[^@/?\s]*)@)?"
    rf"(?P<hosts>{_HOST}(?:,{_HOST})*)"
    r"(?:/(?P<database>[^@/?\s:]*))?"
    r"(?:\?(?P<query>[^@\s]*))?"
)

_KEY_VALUE: Final = re.compile(r"(?:^|(?<=\s))(\w+)\s*=\s*([^\s=]*)(?=\s|$)")

#: A file name, given where an address belongs. ``:`` ``@`` ``=`` ``?`` are
#: what an address with a login has and a file name has not.
_PATH: Final = re.compile(r"(?:~|\.{1,2})?/(?!/)[^:@=?]*")

_SECRET_KEYS: Final = frozenset({"password", "sslpassword"})


def _summary(kind: str, host: str, port: str, database: str) -> str:
    bits = [f"db={database or '?'}"]
    if host:
        bits.insert(0, f"host={host}")
    if port:
        bits.append(f"port={port}")
    return f"{kind}[{' '.join(bits)}]"


def _split_hosts(hosts: str) -> tuple[str, str]:
    """``h1:1,h2:2`` as ``("h1,h2", "1,2")``."""
    names, ports = [], []
    for item in hosts.split(","):
        port = re.search(r":(\d*)$", item) if not item.endswith("]") else None
        names.append((item[: port.start()] if port else item).strip("[]"))
        ports.append(port[1] if port else "")
    return ",".join(names), ",".join(ports) if any(ports) else ""


def mask_address(address: str) -> str:
    """A summary of ``address`` that never holds a password.

    A well-formed URI becomes ``postgres[host=... db=... port=...]`` (with its
    own scheme when that is another one), the ``key=value`` form becomes
    ``key=value[...]``, and the path of a file stays as it is. For any other
    text the answer is :data:`HIDDEN`.
    """
    uri = _URI.fullmatch(address)
    if uri:
        host, port = _split_hosts(uri["hosts"])
        query = dict(parse_qsl(uri["query"] or ""))
        return _summary(
            "postgres" if uri["scheme"] == "postgresql" else uri["scheme"],
            host or query.get("host", ""),
            port or query.get("port", ""),
            uri["database"] or query.get("dbname", ""),
        )
    if "://" not in address and not re.search(r"['\"\\@]", address):
        values = dict(_KEY_VALUE.findall(address))
        if values.keys() & {"host", "hostaddr", "dbname", "password", "user"}:
            return _summary(
                "key=value",
                values.get("host") or values.get("hostaddr", ""),
                values.get("port", ""),
                values.get("dbname", ""),
            )
    if _PATH.fullmatch(address):
        return address
    return HIDDEN


def driver_message(exc: BaseException, address: str) -> str:
    """The text of a driver's error about ``address``, without its password.

    libpq repeats parts of an address that it cannot read, and takes a part of
    an unencoded password for the host name. So its text is only shown for an
    address in the expected form, and the password is replaced in it.
    """
    if mask_address(address) == HIDDEN:
        return (
            f"{type(exc).__name__}; its text is not shown, because the address "
            "is malformed and the text may repeat a password. Percent-encode "
            "special characters in the password (@ is %40, / is %2F, ? is %3F)"
        )
    uri = _URI.fullmatch(address)
    if uri:
        found = [(uri["login"] or "").partition(":")[2]]
        pairs = [item.split("=", 1) for item in (uri["query"] or "").split("&")]
    else:
        found = []
        pairs = _KEY_VALUE.findall(address)
    found += [pair[1] for pair in pairs if len(pair) == 2 and pair[0] in _SECRET_KEYS]
    text = str(exc)
    # The longest first: a short one can be a part of a longer one.
    secrets = {form for raw in found for form in (raw, unquote(raw)) if form}
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "***")
    return text


# EOF
