#!/usr/bin/env python3
"""How long opening a Postgres store may take — the bounds, in one place.

Two bounds, and they are not the same thing:

``SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S`` (default 15 s; 2 s in a migration)
    PostgreSQL's ``lock_timeout`` inside the schema-setup transaction. It
    bounds each LOCK wait — and only lock waits. A statement that is slow for
    any other reason is not covered, and N bounded waits add up to N times
    the bound.

``SCITEX_STORE_OPEN_TIMEOUT_S`` (default 60 s), or ``Store(open_timeout=)``
    A wall-clock deadline on the WHOLE open: connect, catalogue probes,
    advisory lock, DDL. When it expires the running statement is cancelled
    on the server (a cancel request, not a client-side abandon, so nothing is
    left running behind the caller) and
    :class:`~.._errors.StoreOpenTimeoutError` is raised.

Why the second exists: scitex-python CI, 2026-12-02, ``stx.io.save`` ->
scitex-clew post-save hook -> ``Store()`` sat in one DDL statement for the
full 60 s pytest timeout with the 15 s lock bound already in force
(scitex-dev 0.68.3). Whatever the server was doing, it was not a lock wait
that ``lock_timeout`` governs, and a save must not be held by provenance
bookkeeping however the server misbehaves.
"""

from __future__ import annotations

import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

__all__ = [
    "MIGRATION_LOCK_TIMEOUT_S",
    "OPEN_TIMEOUT_ENV",
    "SCHEMA_LOCK_TIMEOUT_ENV",
    "blocking_detail",
    "is_lock_timeout",
    "open_deadline",
    "schema_lock_timeout_ms",
    "store_open_timeout_s",
]

#: Env var: seconds Store construction may wait for its schema/DDL locks.
SCHEMA_LOCK_TIMEOUT_ENV = "SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S"
_DEFAULT_SCHEMA_LOCK_TIMEOUT_S = 15.0

#: The default for ``migrate_store``, whose stores are in use. PostgreSQL lets
#: every later reader queue behind a waiting ALTER TABLE, so the time a
#: migration waits is the time all users of the store stand still.
MIGRATION_LOCK_TIMEOUT_S = 2.0

#: Env var: seconds a whole Store construction may take (connect + setup).
OPEN_TIMEOUT_ENV = "SCITEX_STORE_OPEN_TIMEOUT_S"
_DEFAULT_OPEN_TIMEOUT_S = 60.0

#: How long the cancel request itself may take before we give up on it.
_CANCEL_TIMEOUT_S = 5.0

#: After the cancel, how long the backend gets to act on it before the client
#: cuts the connection. A backend inside an fsync cannot act on it at all.
_ABANDON_GRACE_S = 2.0


def schema_lock_timeout_ms(default_s: float = _DEFAULT_SCHEMA_LOCK_TIMEOUT_S) -> int:
    """:data:`SCHEMA_LOCK_TIMEOUT_ENV` in ms, else ``default_s``; must be > 0.

    Zero would mean "wait forever" to PostgreSQL, which is exactly what this
    bound exists to rule out, so it is refused rather than honoured.
    """
    raw = os.environ.get(SCHEMA_LOCK_TIMEOUT_ENV, "").strip()
    seconds = float(raw) if raw else default_s
    if not seconds > 0:
        raise ValueError(f"{SCHEMA_LOCK_TIMEOUT_ENV} must be > 0 seconds, got {raw!r}")
    return max(1, int(seconds * 1_000))


def store_open_timeout_s(explicit: float | None = None) -> float:
    """The open deadline: ``explicit``, else :data:`OPEN_TIMEOUT_ENV`, else 60 s.

    Must be > 0 for the same reason as :func:`schema_lock_timeout_ms`: "no
    deadline" is exactly the hang this exists to rule out.
    """
    if explicit is None:
        raw = os.environ.get(OPEN_TIMEOUT_ENV, "").strip()
        seconds = float(raw) if raw else _DEFAULT_OPEN_TIMEOUT_S
        source = f"{OPEN_TIMEOUT_ENV}={raw!r}"
    else:
        seconds = float(explicit)
        source = f"open_timeout={explicit!r}"
    if not seconds > 0:
        raise ValueError(f"the store open deadline must be > 0 seconds, got {source}")
    return seconds


def is_lock_timeout(exc: BaseException) -> bool:
    """Whether ``exc`` is PostgreSQL's ``lock_timeout`` firing."""
    try:
        from psycopg.errors import LockNotAvailable
    except ImportError:  # pragma: no cover - connect() already needed psycopg
        return False
    return isinstance(exc, LockNotAvailable)


def blocking_detail(connection: Any) -> str:
    """Best-effort: which backends hold the locks this session waited on."""
    try:
        row = connection.execute(
            "SELECT string_agg(pid::text || ' ' || coalesce(state, '?') || ' '"
            " || coalesce(left(query, 60), ''), '; ')"
            " FROM pg_stat_activity WHERE pid <> pg_backend_pid()"
            " AND datname = current_database()"
            " AND (state = 'idle in transaction' OR wait_event_type = 'Lock'"
            "      OR backend_xid IS NOT NULL)"
        ).fetchone()
        value = (
            row[0]
            if row is not None and not isinstance(row, dict)
            else (next(iter(row.values())) if row else None)
        )
        return f"candidate holders: {value}" if value else "no holder visible"
    except Exception as exc:  # diagnostics must never mask the timeout
        return f"holders not queryable: {type(exc).__name__}"


def _cancel(connection: Any) -> None:
    """Send a server-side cancel for whatever ``connection`` is running."""
    cancel_safe = getattr(connection, "cancel_safe", None)
    try:
        if cancel_safe is not None:
            cancel_safe(timeout=_CANCEL_TIMEOUT_S)
        else:  # pragma: no cover - psycopg < 3.2
            connection.cancel()
    except Exception:  # noqa: BLE001 - a failed cancel leaves the close below
        pass


def _abandon(connection: Any) -> None:
    """Shut the connection's socket down so a blocked client read returns now.

    ``shutdown`` acts on the socket itself, not on one descriptor, so the
    driver thread waiting on the connection's own fd sees end-of-stream and
    raises instead of waiting for a server that will not answer. The server
    rolls the open's transaction back when it next notices the client is gone.
    """
    try:
        fd = connection.fileno()
        sock = socket.socket(fileno=os.dup(fd))
    except Exception:  # noqa: BLE001 - already closed: nothing left to cut
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    finally:
        sock.close()


@contextmanager
def open_deadline(connection: Any, schema_name: str, seconds: float) -> Iterator[None]:
    """Cancel the statement running on ``connection`` once ``seconds`` elapse.

    A timer thread sends the cancel; the main thread then sees the driver's
    ``QueryCanceled`` and this raises
    :class:`~.._errors.StoreOpenTimeoutError` from it. ``finished`` is set
    under the same lock the timer takes, so a timer that loses the race to a
    completed open never cancels a LATER statement on this connection.
    """
    guard = threading.Lock()
    state = {"finished": False, "fired": False}

    def abandon() -> None:
        with guard:
            if state["finished"]:
                return
            _abandon(connection)

    def fire() -> None:
        with guard:
            if state["finished"]:
                return
            state["fired"] = True
            _cancel(connection)
        # A backend that cannot act on the cancel -- blocked in an fsync on a
        # starved disk, frozen, or unreachable -- keeps the caller waiting no
        # matter what the server was asked. Give the cancel a short grace,
        # then cut the connection on the client side.
        follow_up = threading.Timer(_ABANDON_GRACE_S, abandon)
        follow_up.daemon = True
        follow_up.start()

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    try:
        yield
    except Exception as exc:
        if not state["fired"]:
            raise
        from .._errors import StoreOpenTimeoutError

        raise StoreOpenTimeoutError(
            f"Store {schema_name!r}: opening took longer than {seconds:g} s and "
            f"was cancelled ({type(exc).__name__}). The server did not finish "
            "the store's setup statements in time -- a stalled or overloaded "
            "server, or a session holding locks the setup needs. Raise "
            f"{OPEN_TIMEOUT_ENV} (or pass open_timeout=) only if a legitimate "
            "migration needs longer."
        ) from exc
    finally:
        with guard:
            state["finished"] = True
        timer.cancel()


# EOF
