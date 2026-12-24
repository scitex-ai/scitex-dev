#!/usr/bin/env python3
"""Opening a Store is bounded as a whole, and a current store opens lock-free.

The incident (scitex-python CI, 2026-12-02): ``stx.io.save`` ->
scitex-clew's post-save hook -> ``Store()`` sat inside one setup DDL
statement for the full 60 s pytest timeout, although the 15 s
``lock_timeout`` was already in force. ``lock_timeout`` bounds LOCK waits
only; a statement slow for any other reason was unbounded, and several
bounded waits add up. These tests pin the two properties that close it:

1. the OPEN DEADLINE cancels a setup statement that stalls without waiting
   on any lock (reproduced with an event trigger that sleeps inside DDL --
   a real server-side stall, no mocks), and
2. a store that is already current opens WITHOUT the advisory lock, so a
   steady-state open never queues behind a session migrating that store.

Plus the concurrency contract: several PROCESSES opening one fresh store at
the same moment all succeed within a bound.

Real PostgreSQL via ``conftest.BASE_DSN`` (a configured cluster or a
throwaway one); never the fleet store. Every Store() runs in a thread or
process with a HARD join timeout, so a regression fails instead of hanging.
"""

from __future__ import annotations

import multiprocessing
import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator

import pytest
from scitex_dev.store import (
    FieldKind,
    FieldPolicy,
    FieldRole,
    MergeRule,
    Schema,
    Store,
    StoreOpenTimeoutError,
    WriterPolicy,
    host_store,
)
from scitex_dev.store._dialect._postgres_bounds import (
    OPEN_TIMEOUT_ENV,
    SCHEMA_LOCK_TIMEOUT_ENV,
)

from .conftest import BASE_DSN, scoped_dsn

#: Seconds a thread/process may run before the test calls it a hang.
HARD_TIMEOUT_S = 30.0
PROCESSES = 6
#: N processes opening at once may take this long, or on a slow machine as long
#: as this many opens of one process alone, measured there before and after.
CONCURRENT_OPEN_BOUND_S = 20.0
CONCURRENT_OPEN_BOUND_OPENS = 4 * PROCESSES
#: Where a process gives up. Above the bound, so that a queue on a busy machine
#: (CI, 2026-12-24: more than 15 s for the schema lock) is measured, not cut off.
CONCURRENT_GIVE_UP_S = 90.0
SCHEMA_NAME = "opendl"


def _schema() -> Schema:
    return Schema(
        name=SCHEMA_NAME,
        fields={
            "k": FieldPolicy(
                kind=FieldKind.INTEGER,
                role=FieldRole.IDENTITY,
                required=True,
                merge=MergeRule.IMMUTABLE,
                indexed=False,
            ),
            "v": FieldPolicy(
                kind=FieldKind.TEXT,
                role=FieldRole.DATA,
                required=False,
                merge=MergeRule.LAST_WRITER_WINS,
                indexed=True,
            ),
        },
    )


def _open(target, open_timeout: float | None = None) -> Store:
    return Store(
        target,
        _schema(),
        node=socket.gethostname(),
        writer_policy=WriterPolicy.MULTI_WRITER,
        actor="test",
        open_timeout=open_timeout,
    )


def _open_in_thread(target, open_timeout: float | None = None) -> dict:
    outcome: dict = {}

    def run() -> None:
        started = time.monotonic()
        try:
            _open(target, open_timeout).close()
            outcome["result"] = "opened"
        except BaseException as exc:  # noqa: BLE001 - the type is the assertion
            outcome["result"] = type(exc).__name__
        outcome["seconds"] = time.monotonic() - started

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(HARD_TIMEOUT_S)
    outcome.setdefault("result", "HUNG")
    return outcome


@pytest.fixture
def fresh_schema() -> Iterator[dict]:
    """A throwaway PostgreSQL schema with SCITEX_STORE_DSN pointed into it."""
    psycopg = pytest.importorskip("psycopg")
    name = f"test_opendl_{uuid.uuid4().hex[:12]}"
    try:
        admin = psycopg.connect(BASE_DSN, connect_timeout=5, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.skip(f"no usable PostgreSQL: {str(exc).splitlines()[0]}")
    admin.execute(f'CREATE SCHEMA "{name}"')
    saved = {
        k: os.environ.get(k) for k in ("SCITEX_STORE_DSN", SCHEMA_LOCK_TIMEOUT_ENV)
    }
    os.environ["SCITEX_STORE_DSN"] = scoped_dsn(name)
    try:
        yield {
            "name": name,
            "admin": admin,
            "dsn": scoped_dsn(name),
            "target": host_store(pkg="test_opendl", name=SCHEMA_NAME),
        }
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        admin.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
        admin.close()


@pytest.fixture
def stalled_ddl(fresh_schema) -> Iterator[dict]:
    """DDL in the test schema stalls 30 s server-side, holding no lock we wait on.

    An event trigger is a database-wide object and needs a superuser, so this
    SKIPS where the role is not one. The function sleeps only when
    ``current_schema()`` is this test's schema, so concurrent tests elsewhere
    in the database are unaffected.
    """
    admin = fresh_schema["admin"]
    is_super = admin.execute(
        "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
    ).fetchone()[0]
    if not is_super:
        pytest.skip("an event trigger (the server-side stall) needs a superuser role")
    tag = uuid.uuid4().hex[:12]
    fn, trig = f"public.test_stall_fn_{tag}", f"test_stall_trg_{tag}"
    admin.execute(
        f"CREATE FUNCTION {fn}() RETURNS event_trigger LANGUAGE plpgsql AS $$ "
        f"BEGIN IF current_schema() = '{fresh_schema['name']}' THEN "
        "PERFORM pg_sleep(30); END IF; END $$"
    )
    admin.execute(
        f"CREATE EVENT TRIGGER {trig} ON ddl_command_start EXECUTE FUNCTION {fn}()"
    )
    try:
        yield fresh_schema
    finally:
        admin.execute(f"DROP EVENT TRIGGER IF EXISTS {trig}")
        admin.execute(f"DROP FUNCTION IF EXISTS {fn}()")


def test_a_setup_statement_stalled_without_a_lock_is_cancelled_at_the_deadline(
    stalled_ddl,
):
    # Arrange -- the stall is not a lock wait, so lock_timeout cannot end it.
    target = stalled_ddl["target"]
    # Act
    outcome = _open_in_thread(target, open_timeout=2.0)
    # Assert
    assert outcome["result"] == StoreOpenTimeoutError.__name__


def test_the_cancelled_open_returns_near_its_deadline(stalled_ddl):
    # Arrange
    target = stalled_ddl["target"]
    # Act
    outcome = _open_in_thread(target, open_timeout=2.0)
    # Assert -- the deadline, not the 30 s stall, decides when the caller is freed
    assert outcome.get("seconds", HARD_TIMEOUT_S) < 10.0


@pytest.fixture
def frozen_backend(stalled_ddl) -> Iterator[dict]:
    """Freeze (SIGSTOP) the backend running the open's stalled DDL.

    A frozen backend cannot act on a cancel, exactly like one blocked in an
    fsync on a starved disk -- the 2026-12-03 scitex-python CI service logged
    a 72 s checkpoint with 31.8 s of sync while a save sat in setup DDL.
    Needs the server's processes to be signallable by this user (true for
    the throwaway cluster); SKIPS otherwise. SIGCONT on teardown.
    """
    import signal

    stalled_ddl["frozen"] = []

    def freeze_when_sleeping() -> None:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            pids = [
                row[0]
                for row in stalled_ddl["admin"].execute(
                    "SELECT pid FROM pg_stat_activity WHERE wait_event = 'PgSleep'"
                )
            ]
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGSTOP)
                    stalled_ddl["frozen"].append(pid)
                except OSError:
                    pass
            if pids:
                return
            time.sleep(0.05)

    def open_while_frozen() -> dict:
        freezer = threading.Thread(target=freeze_when_sleeping, daemon=True)
        freezer.start()
        outcome = _open_in_thread(stalled_ddl["target"], open_timeout=2.0)
        freezer.join(1)
        if not stalled_ddl["frozen"]:
            pytest.skip(
                "could not signal the server's backend (not this user's cluster)"
            )
        return outcome

    stalled_ddl["open_while_frozen"] = open_while_frozen
    try:
        yield stalled_ddl
    finally:
        for pid in stalled_ddl["frozen"]:
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:
                pass


def test_an_open_whose_backend_cannot_act_on_the_cancel_still_returns(frozen_backend):
    # Arrange -- the backend will be frozen once it sits in the stalled DDL
    run = frozen_backend["open_while_frozen"]
    # Act
    outcome = run()
    # Assert -- freed by the client-side cut, not by the (frozen) server
    assert (
        outcome["result"] == StoreOpenTimeoutError.__name__
        and outcome["seconds"] < 10.0
    )


def test_a_current_store_opens_while_another_session_holds_its_schema_lock(
    fresh_schema,
):
    # Arrange -- the store exists; a migrator holds the schema advisory lock.
    _open(fresh_schema["target"]).close()
    psycopg = pytest.importorskip("psycopg")
    holder = psycopg.connect(fresh_schema["dsn"], connect_timeout=5)
    holder.execute(
        "SELECT pg_advisory_xact_lock(hashtext(current_schema() || ':' || %s))",
        (f"{SCHEMA_NAME}_oplog",),
    )
    os.environ[SCHEMA_LOCK_TIMEOUT_ENV] = "10"
    try:
        # Act
        outcome = _open_in_thread(fresh_schema["target"])
    finally:
        holder.rollback()
        holder.close()
    # Assert -- opened, without queueing behind the held lock
    assert outcome["result"] == "opened" and outcome["seconds"] < 5.0


def _open_in_process(
    dsn: str, ready, start: multiprocessing.synchronize.Event, results
) -> None:
    os.environ["SCITEX_STORE_DSN"] = dsn
    os.environ[SCHEMA_LOCK_TIMEOUT_ENV] = str(CONCURRENT_GIVE_UP_S)
    os.environ[OPEN_TIMEOUT_ENV] = str(CONCURRENT_GIVE_UP_S)
    target = host_store(pkg="test_opendl", name=SCHEMA_NAME)
    ready.release()
    start.wait(CONCURRENT_GIVE_UP_S)
    began = time.monotonic()
    try:
        _open(target).close()
        results.put(("opened", time.monotonic() - began))
    except BaseException as exc:  # noqa: BLE001 - reported to the parent
        results.put((f"{type(exc).__name__}: {exc}"[:200], time.monotonic() - began))


@pytest.fixture
def seconds_alone(fresh_schema):
    """Seconds one process alone needs, now, to open a store that is not there yet."""
    admin, dsn = fresh_schema["admin"], os.environ["SCITEX_STORE_DSN"]
    made: list[str] = []

    def measure() -> float:
        name = f"{fresh_schema['name']}_{len(made)}"
        admin.execute(f'CREATE SCHEMA "{name}"')
        made.append(name)
        os.environ["SCITEX_STORE_DSN"] = scoped_dsn(name)
        os.environ[SCHEMA_LOCK_TIMEOUT_ENV] = str(CONCURRENT_GIVE_UP_S)
        try:
            target = host_store(pkg="test_opendl", name=SCHEMA_NAME)
            began = time.monotonic()
            _open(target, CONCURRENT_GIVE_UP_S).close()
            return time.monotonic() - began
        finally:
            os.environ["SCITEX_STORE_DSN"] = dsn

    yield measure
    for name in made:
        admin.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')


def test_processes_opening_one_fresh_store_at_once_all_finish_within_the_bound(
    fresh_schema, seconds_alone
):
    # Arrange -- separate PROCESSES (xdist workers are processes), one start gun
    # that waits until all of them have started and imported.
    alone = seconds_alone()
    ctx = multiprocessing.get_context("spawn")
    ready, start, results = ctx.Semaphore(0), ctx.Event(), ctx.Queue()
    procs = [
        ctx.Process(
            target=_open_in_process, args=(fresh_schema["dsn"], ready, start, results)
        )
        for _ in range(PROCESSES)
    ]
    for proc in procs:
        proc.start()
    for _ in procs:
        ready.acquire(timeout=CONCURRENT_GIVE_UP_S)
    # Act
    start.set()
    hung_at = time.monotonic() + CONCURRENT_GIVE_UP_S + 10
    outcomes = []
    for _ in procs:
        try:
            outcomes.append(results.get(timeout=max(0.1, hung_at - time.monotonic())))
        except Exception:  # noqa: BLE001 - a missing result is a hang
            outcomes.append(("HUNG", CONCURRENT_GIVE_UP_S))
    for proc in procs:
        proc.join(5)
        if proc.is_alive():
            proc.kill()
    slowest = max(seconds for _, seconds in outcomes)
    alone = max(alone, seconds_alone())
    # Assert
    assert [r for r, _ in outcomes] == ["opened"] * PROCESSES and slowest < max(
        CONCURRENT_OPEN_BOUND_S, CONCURRENT_OPEN_BOUND_OPENS * alone
    ), f"slowest {slowest:.1f} s, one alone {alone:.2f} s"


# EOF
