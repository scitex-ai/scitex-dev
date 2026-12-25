#!/usr/bin/env python3
"""An ephemeral store, so a consumer can test the code that uses one.

WHY THIS MODULE EXISTS. Three packages hit the same wall on the same day —
2026-08-29 — and each diagnosed it independently before comparing notes:

  scitex-scholar  "No ephemeral/test target — the sharpest one. A package
                   whose CI runs off-fleet cannot test ANY store-touching
                   path." It shipped with its store round-trips verified by
                   hand rather than by the suite.
  scitex-writer   "No hermetic test backend. Each consumer must copy sac's
                   ~200-line pg_schema fixture."
  scitex-dev      Its own CI could not run the store suite at all: the runner
                   is refused by the primary with `fe_sendauth: no password
                   supplied`, and the instance on the runner's own host is a
                   read-only standby, so `CREATE SCHEMA` raises there.

Before the second engine was removed, a test could open a throwaway
file-backed store and that was the affordance. Removing the engine removed
the affordance, and nothing replaced it — so the honest reading is that this
module is part of that removal rather than a new feature.

WHAT IT DOES NOT DO. It does not weaken the rule it serves. There is still
one storage engine; this hands out a real PostgreSQL, either a throwaway
SCHEMA on a cluster you already have or a whole throwaway CLUSTER started for
the test session and thrown away after. Nothing here is a fake, a stub or an
in-memory shim: a test that passes against this passes against the engine
that ships.

THE ORDER OF PREFERENCE IS DELIBERATE:

  1. ``SCITEX_TEST_PG_DSN`` if set: a server that somebody declared to be
     disposable. A CI workflow sets it for the service container it started.
     Never ``SCITEX_STORE_DSN``, which names a deployment's real store.
  2. otherwise a private cluster via ``initdb``, if the binaries are present.
  3. otherwise SKIP, naming both routes and how to get either.

Step 1 checks ``pg_is_in_recovery()`` rather than assuming. A standby accepts
the connection and refuses the DDL, which is exactly the shape that made this
suite report green while running nothing.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

from ._host import STORE_DSN_ENV
from ._mask import driver_message
from ._testing_process import _run_bootstrap
from ._testing_target import TEST_PG_DSN_ENV, refusal_reason

__all__ = [
    "TEST_PG_DSN_ENV",
    "ephemeral_cluster_dsn",
    "ephemeral_schema",
    "writable_dsn",
]

#: How long to wait for a freshly started postmaster to accept connections.
_START_TIMEOUT_SECONDS = 30.0

#: Part of the socket's file name in a throwaway cluster; no TCP port is opened.
_SOCKET_PORT = 5432


def _writability(dsn: str) -> tuple[bool, str]:
    """Whether ``dsn`` accepts writes, AND THE REASON IT DOES NOT.

    Returns the reason rather than a bare bool because the three ways this
    fails need three different repairs, and a caller that collapses them
    reports the wrong one. An earlier version of this module did exactly
    that: its refusal told the reader "a standby answers pg_is_in_recovery()
    = true" whenever any route failed — including when the connection had
    never been established. An error that states an unmeasured cause sends
    the next person to fix the wrong thing.

      unreachable  -> the address, the port, the firewall, the credential
      read-only    -> the address is right and points at the wrong ROLE
      no driver    -> the interpreter, not the database
    """
    try:
        import psycopg
    except ImportError:  # pragma: no cover - callers importorskip first
        return False, "the psycopg driver is not installed"
    try:
        with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as conn:
            in_recovery = conn.execute("SELECT pg_is_in_recovery()").fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - report it, do not guess at it
        return False, f"unreachable: {driver_message(exc, dsn).splitlines()[0][:120]}"
    if in_recovery:
        return False, "reachable but READ-ONLY (pg_is_in_recovery() is true)"
    return True, "writable"


def _refusal(dsn: str) -> str | None:
    """Why tests must not connect to ``dsn``, or ``None``. Opens nothing."""
    try:
        return refusal_reason(dsn)
    except ImportError:  # pragma: no cover - callers importorskip first
        return "the psycopg driver is not installed"


def _is_writable(dsn: str) -> bool:
    """Whether ``dsn`` accepts writes. See :func:`_writability` for why not."""
    return _writability(dsn)[0]


def _pg_bin(name: str) -> str | None:
    """Locate a PostgreSQL server binary — the same search the local store uses.

    Debian and Ubuntu keep ``initdb`` and ``pg_ctl`` out of PATH under
    ``/usr/lib/postgresql/<major>/bin``; Homebrew, conda and the ``pgserver``
    wheel each have their own layout. See :func:`._local.pg_bin`.
    """
    from ._local import pg_bin

    return pg_bin(name)


# A throwaway cluster is deleted when the context exits, so crash safety buys
# nothing — but every fsync it issues still reaches the shared disk. initdb
# alone fsyncs the whole new data directory, and a running server flushes WAL
# on every commit plus a checkpoint at shutdown. On a CI host whose consumer
# NVMe was measured at ~2 s write latency under eight concurrent jobs
# (2026-11-27), those flushes stalled every other job on the machine, including
# GitHub service containers that then failed their start-up health check.
# PostgreSQL documents exactly these settings for disposable clusters
# ("Non-Durable Settings", runtime-config docs).
INITDB_NO_SYNC = "--no-sync"
NON_DURABLE_SERVER_SETTINGS = (
    "-c fsync=off",
    "-c synchronous_commit=off",
    "-c full_page_writes=off",
)


@contextlib.contextmanager
def ephemeral_cluster_dsn() -> Iterator[str]:
    """Start a private PostgreSQL, yield its DSN, and destroy it after.

    The cluster lives in a temporary directory, listens on a UNIX socket in
    that same directory, so it cannot collide with a real instance on a port.
    An ambient ``PGPORT`` must not choose the port, which names the socket
    file: with one, the DSN states the port. Without one it does not, because
    some callers accept only a DSN whose single option is ``host``.
    It uses trust authentication inside its owned temporary directory and is
    removed on exit whether or not the test passed. It runs non-durable
    (``initdb --no-sync``, ``fsync=off``): the data is discarded anyway, and
    the flushes would otherwise load the disk other jobs share. Bootstrap
    failures retain their original exception type and log bounded, escaped
    output tails.

    Raises ``RuntimeError`` when the binaries are absent — the caller decides
    whether that is a skip or a failure, because the answer differs by
    package. Do not turn it into a skip here.
    """
    initdb, pg_ctl = _pg_bin("initdb"), _pg_bin("pg_ctl")
    if not initdb or not pg_ctl:
        raise RuntimeError(
            "PostgreSQL server binaries (initdb, pg_ctl) are not installed, so "
            "no throwaway cluster can be started. Install the server package "
            "(Debian/Ubuntu: `postgresql`), or point "
            f"{TEST_PG_DSN_ENV} at a disposable server on this machine."
        )

    root = Path(tempfile.mkdtemp(prefix="scitex-store-test-"))
    data, sock, log = root / "data", root / "run", root / "postmaster.log"
    sock.mkdir()
    try:
        dsn = f"postgresql://postgres@/postgres?host={sock}"
        if os.environ.get("PGPORT", str(_SOCKET_PORT)) != str(_SOCKET_PORT):
            dsn += f"&port={_SOCKET_PORT}"
        redirected = _refusal(dsn)
        if redirected:
            raise RuntimeError(f"it could not be reached: {redirected}")
        _run_bootstrap(
            [
                initdb,
                "-D",
                str(data),
                "-A",
                "trust",
                "--encoding=UTF8",
                "-U",
                "postgres",
                INITDB_NO_SYNC,
            ],
            stage="initdb",
            # 120 s was not enough on a machine shared by many jobs (2026-12-24).
            timeout=300,
        )
        # ``-l`` is REQUIRED, not tidiness. Without it the postmaster pg_ctl
        # forks inherits this process's captured stdout/stderr pipes and holds
        # them open for its whole life, so ``capture_output`` blocks reading
        # them until the timeout even though pg_ctl itself already exited 0.
        # Observed on the org runners as a 120s TimeoutExpired whose traceback
        # reads ``Popen: returncode: 0``.
        _run_bootstrap(
            [
                pg_ctl,
                "-D",
                str(data),
                "-l",
                str(log),
                "-o",
                " ".join(
                    [
                        f"-k {sock} -h '' -p {_SOCKET_PORT}",
                        *NON_DURABLE_SERVER_SETTINGS,
                    ]
                ),
                "-w",
                "-t",
                str(int(_START_TIMEOUT_SECONDS)),
                "start",
            ],
            stage="pg_ctl start",
            timeout=120,
        )
        deadline = time.monotonic() + _START_TIMEOUT_SECONDS
        while not _is_writable(dsn):
            if time.monotonic() > deadline:
                raise RuntimeError(
                    f"a throwaway cluster started under {root} but never "
                    "accepted a writable connection"
                )
            time.sleep(0.2)
        yield dsn
    finally:
        with contextlib.suppress(Exception):
            subprocess.run(
                [pg_ctl, "-D", str(data), "-m", "immediate", "stop"],
                capture_output=True,
                timeout=60,
            )
        shutil.rmtree(root, ignore_errors=True)


@contextlib.contextmanager
def writable_dsn() -> Iterator[str]:
    """A DSN that is known to accept writes, by whichever route works.

    Two routes, and **the managed store is not one of them**:

    1. ``SCITEX_TEST_PG_DSN``, when set. It must name a disposable server on
       this machine (:func:`._testing_target.refusal_reason`) that accepts
       writes. If it does not, ``RuntimeError``: a declared server that cannot
       be used is a mistake to correct, not a reason to use another one.
    2. Otherwise a private throwaway cluster, ``RuntimeError`` when that
       cannot be started either.

    ``SCITEX_STORE_DSN`` is not read as a target. When only that variable is
    set, a warning says so and the second route is taken; nothing connects to
    the server it names. The caller turns ``RuntimeError`` into a skip or a
    failure.

    Each process that enters this without ``SCITEX_TEST_PG_DSN`` starts a
    cluster of its own. A suite with parallel workers can start one, and hand
    the yielded DSN to its workers in ``SCITEX_TEST_PG_DSN``.
    """
    declared = os.environ.get(TEST_PG_DSN_ENV)
    if declared:
        why = _refusal(declared)
        if why is None:
            ok, why = _writability(declared)
            if ok:
                yield declared
                return
        raise RuntimeError(
            f"{TEST_PG_DSN_ENV} cannot be used for tests: {why}. Tests create "
            "and drop schemas, so it must name a disposable PostgreSQL on this "
            "machine (loopback or UNIX socket) that accepts writes. Unset it "
            "to let the tests start a private throwaway cluster."
        )

    if os.environ.get(STORE_DSN_ENV):
        from scitex_logging import getLogger

        getLogger(__name__).warning(
            f"{STORE_DSN_ENV} is set, but it names a deployment's store and "
            "tests do not connect to it. Starting a private throwaway cluster. "
            f"To choose a disposable server, set {TEST_PG_DSN_ENV}."
        )

    # THERE IS NO SECOND ROUTE ANY MORE, AND DELETING IT IS THE POINT.
    #
    # This used to be `host_store(...)`, measured for writability and USED when
    # writable. That was safe ONLY BY ACCIDENT. host_store's default resolved to
    # this host's UNIX socket; every host's local node is a READ-ONLY REPLICA of
    # the one central primary; so the measurement answered "not writable" and the
    # run fell through to a throwaway cluster. Nothing anywhere declared "a test
    # must not reach the fleet store" — the topology merely happened to enforce
    # it, and that unstated accident was load-bearing.
    #
    # The commit this one accompanies makes the default resolve to the central
    # primary, which is correct for every real caller and INVERTS this route:
    # host_store() then returns the fleet's only WRITABLE node, `_writability`
    # answers yes, and this function hands the test suite THE PRODUCTION BOARD.
    # The conftest guard downstream does not catch it — it refuses a read-only
    # STANDBY, which is exactly the thing that used to save us, so making the
    # target not-a-standby makes that guard PASS. And the caller doing it is
    # `conftest.BASE_DSN` at MODULE scope, so `pytest --collect-only` is enough.
    #
    # THE CONFIGURED DSN WAS THE SAME HOLE, ONE STEP EARLIER. Until 2026-12-25
    # the first route was SCITEX_STORE_DSN, "whatever the caller configured". On
    # a host of a deployment nobody configured it for a test: every process has
    # it, and it names the production store. So a plain `pytest` connected
    # there. The variable cannot tell a disposable server from a managed one,
    # and it is no longer read as a target.
    try:
        with ephemeral_cluster_dsn() as dsn:
            yield dsn
    except RuntimeError as exc:
        raise RuntimeError(
            "No writable PostgreSQL is available for tests.\n"
            f"  {TEST_PG_DSN_ENV} is unset\n"
            f"  {STORE_DSN_ENV} and this host's store: NOT TRIED, "
            "deliberately. They hold a user's or a deployment's real records.\n"
            f"  a throwaway cluster: {exc}"
        ) from None


@contextlib.contextmanager
def ephemeral_schema(dsn: str, *, prefix: str = "test") -> Iterator[str]:
    """Create a uniquely named schema on ``dsn``, yield a DSN scoped to it.

    The yielded DSN carries ``search_path``, so an unqualified ``CREATE
    TABLE`` lands inside the schema and the whole thing is removed by one
    ``DROP SCHEMA ... CASCADE``. That is what keeps a test off the live store
    without needing a second database.

    Raises ``RuntimeError``, before any connection, when ``dsn`` does not name
    a disposable server on this machine: the schema would be created in the
    catalogue of a store that holds real records.
    """
    refused = _refusal(dsn)
    if refused:
        raise RuntimeError(
            f"no test schema is created with this DSN: {refused}. Use "
            "writable_dsn() to get a disposable server."
        )
    import psycopg

    name = f"{prefix}_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{name}"')
    try:
        joiner = "&" if "?" in dsn else "?"
        yield f"{dsn}{joiner}options=-csearch_path%3D{name}"
    finally:
        with contextlib.suppress(Exception):
            with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as conn:
                conn.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')


# EOF
