#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: scitex_dev/_core/_report_secrets.py

"""Take the values of secret environment variables out of a pytest report.

pytest prints the arguments of a failing function, both sides of a failing
comparison and what a test printed. A test that holds a copy of ``os.environ``,
or calls ``subprocess.run(..., env=..., check=True)``, so writes tokens into the
terminal and the CI log when it fails (2026-12-24: a fixture did). There are
hundreds of such copies and pytest prints frames that no test wrote, so the
report is cleaned, not the tests.

The value is searched, not a format: whatever a credential looks like, it is
found if a variable with a telling name holds it. NOT covered: a secret that
is in no such variable, output shown live with ``-s``, and a debugger.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

#: Names whose values are secrets. Wider than ``trace_env.is_secret_shaped``,
#: which asks about the last part of a name only: here a needless
#: ``<value of X>`` costs little and a missed one is a leak.
_NAME = re.compile(
    r"API_?KEY|_KEY$|^KEY$|KEY_ID$|SECRET|TOKEN|BEARER|PASSWORD|PASSWD|PASSPHRASE"
    r"|_PASS$|_PAT$|CREDENTIAL|PRIVATE_?KEY|AUTH(?!ORS?(?:_|$))|COOKIE",
    re.IGNORECASE,
)
_URL_PASSWORD = re.compile(r"://[^/\s:@]*:([^/\s@]+)@")

#: Shorter values are ordinary words ("true", "test") and stay.
MIN_LENGTH = 8
#: Where pytest shortened a text with "...", this much of a value is enough.
MIN_PART = 4


def secret_values(environ: Mapping[str, str]) -> dict[str, str]:
    """``{value: variable name}`` for every value that must not be printed."""
    found: dict[str, str] = {}
    for name, value in environ.items():
        parts = _URL_PASSWORD.findall(value)
        if _NAME.search(name) and not value.startswith(("/", "~")):
            parts += [value, *value.splitlines()]
        for part in parts:
            if len(part) >= MIN_LENGTH:
                found.setdefault(part, name)
                found.setdefault(repr(part)[1:-1], name)
    return found


def clean_text(text: str, secrets: Mapping[str, str]) -> str:
    """``text`` with every secret, also a shortened one, replaced by its name."""
    for value in sorted(secrets, key=len, reverse=True):
        text = text.replace(value, f"<value of {secrets[value]}>")
    if "..." not in text:
        return text
    pieces = text.split("...")
    for value, name in secrets.items():
        for i in range(len(pieces) - 1):
            pieces[i] = _without_start(pieces[i], value, name)
            pieces[i + 1] = _without_end(pieces[i + 1], value, name)
    return "...".join(pieces)


def _without_start(piece: str, value: str, name: str) -> str:
    """``piece`` stands before a cut: drop the start of ``value`` it ends with."""
    if value[:MIN_PART] not in piece[-len(value) :]:
        return piece
    for n in range(len(value) - 1, MIN_PART - 1, -1):
        if piece.endswith(value[:n]):
            return f"{piece[:-n]}<start of {name}>"
    return piece


def _without_end(piece: str, value: str, name: str) -> str:
    """``piece`` stands after a cut: drop the end of ``value`` it starts with."""
    if value[-MIN_PART:] not in piece[: len(value)]:
        return piece
    for n in range(len(value) - 1, MIN_PART - 1, -1):
        if piece.startswith(value[-n:]):
            return f"<end of {name}>{piece[n:]}"
    return piece


def clean_report(report, secrets: Mapping[str, str]) -> None:
    """Clean everything a pytest report shows, in place."""
    if not secrets:
        return
    seen: set[int] = set()

    def clean(item):
        if isinstance(item, str):
            return clean_text(item, secrets)
        if isinstance(item, list):
            item[:] = [clean(x) for x in item]
        elif type(item) is tuple:
            return tuple(clean(x) for x in item)
        elif type(item).__module__.startswith("_pytest.") and id(item) not in seen:
            seen.add(id(item))
            for key, value in list(vars(item).items()):
                object.__setattr__(item, key, clean(value))
        return item

    report.longrepr = clean(report.longrepr)
    report.sections = clean(report.sections)


# EOF
