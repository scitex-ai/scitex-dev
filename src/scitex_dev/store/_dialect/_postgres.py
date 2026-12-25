#!/usr/bin/env python3
"""Postgres dialect — the advanced backend.

Use it when a store outgrows one file: several hosts writing concurrently
against the same database, or a dataset that wants real indexes and a
query planner. Everything above the dialect is identical — the same
schema, the same oplog, the same directed replay.

The driver is optional. ``psycopg`` (v3) is imported inside
:meth:`PostgresDialect.connect`, and its absence raises
:class:`~.._errors.DialectUnavailableError` naming the extra to install.
It never degrades to a local file: a caller asking for a shared database
and receiving a private one would watch every write succeed while no peer
ever saw one.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Final

from .._errors import DialectUnavailableError, StoreTargetError
from .._mask import driver_message
from .._policy import FieldKind, Schema
from .._target import Backend, StoreTarget
from . import Dialect

__all__ = ["PostgresDialect"]

_TYPES: Final[dict[FieldKind, str]] = {
    FieldKind.TEXT: "TEXT",
    FieldKind.INTEGER: "BIGINT",
    FieldKind.REAL: "DOUBLE PRECISION",
    FieldKind.BOOL: "BOOLEAN",
    FieldKind.JSON: "JSONB",
    FieldKind.BLOB: "BYTEA",
}

_UDT_KINDS: Final[dict[str, FieldKind]] = {
    "text": FieldKind.TEXT,
    "int8": FieldKind.INTEGER,
    "float8": FieldKind.REAL,
    "bool": FieldKind.BOOL,
    "jsonb": FieldKind.JSON,
    "bytea": FieldKind.BLOB,
}


# The open-time bounds live in ._postgres_bounds; re-exported here because
# callers and tests import them from this module.
from ._postgres_bounds import (
    OPEN_TIMEOUT_ENV,
    SCHEMA_LOCK_TIMEOUT_ENV,
    schema_lock_timeout_ms,
    store_open_timeout_s,
)
from ._postgres_bounds import (
    blocking_detail as _blocking_detail,
)
from ._postgres_bounds import (
    is_lock_timeout as _is_lock_timeout,
)
from ._postgres_bounds import (
    open_deadline as _open_deadline,
)

#: libpq's own floor: connect_timeout below 2 s is treated as 2 s.
_MIN_CONNECT_TIMEOUT_S = 2


class PostgresDialect(Dialect):
    """Speaks Postgres. Stateless."""

    backend = Backend.POSTGRES

    def connect(self, target: StoreTarget, *, timeout: float | None = None) -> Any:
        """Open a psycopg connection to ``target``'s DSN within ``timeout`` s.

        ``timeout`` defaults to the open deadline (:func:`store_open_timeout_s`).
        """
        if target.backend is not Backend.POSTGRES:  # pragma: no cover
            raise StoreTargetError(f"PostgresDialect received {target.describe()}.")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError:
            raise DialectUnavailableError(
                "The Postgres backend needs the 'psycopg' driver, which is "
                "not installed. Install it with `pip install "
                "'scitex-dev[postgres]'` (or `pip install psycopg[binary]`). "
                "There is nothing to fall back to: you asked for a shared "
                "database, and a private local file would accept every write "
                "while no other host ever saw one."
            ) from None

        # The per-user local store (the default when SCITEX_STORE_DSN is
        # unset) is created and started HERE, on first connect, so resolving
        # a target stays inert. Any other DSN is connected to as given.
        from .._local import _local_database, ensure_local_store

        local_database = _local_database(target.dsn)
        if local_database is not None:
            ensure_local_store(local_database)

        try:
            # `.dsn` by name — `str(locator)` renders a credential-free
            # summary precisely so a password cannot reach a log line.
            # The codec in _codec.py addresses columns by name
            # (e.g. record["id"]), so a plain tuple from psycopg is a crash.
            # dict_row makes psycopg return a dict keyed by column name,
            # which is the contract every dialect owes the codec.
            # A connect that never completes (a dropped SYN, a server stuck in
            # startup) is part of the open and must be bounded too; a DSN that
            # states its own connect_timeout keeps it.
            extra: dict = {}
            if "connect_timeout" not in target.dsn:
                extra["connect_timeout"] = max(
                    _MIN_CONNECT_TIMEOUT_S, math.ceil(store_open_timeout_s(timeout))
                )
            connection = psycopg.connect(
                target.dsn, autocommit=True, row_factory=dict_row, **extra
            )
        except Exception as exc:
            raise StoreTargetError(
                f"Cannot connect to Postgres store {target.name!r} at "
                f"{target.locator}: {driver_message(exc, target.dsn)}. "
                "Check the DSN host/port/database and that the role has "
                "CREATE rights — the store creates its tables on first use."
            ) from None
        return connection

    def placeholder(self, index: int) -> str:
        return "%s"

    def quote(self, identifier: str) -> str:
        escaped = identifier.replace('"', '""')
        return f'"{escaped}"'

    def column_type(self, kind: FieldKind) -> str:
        return _TYPES[kind]

    def columns_sql(self, table: str) -> str:
        """Existing column names from `information_schema`, in THIS schema.

        Returns zero rows for a table that does not exist — the caller
        reads that as "nothing to migrate".

        `to_regclass` is deliberately NOT used: it resolves through the whole
        search_path and would report a same-named table in another schema as
        this one. Filtering on `table_name` ALONE had that same exposure, and
        0.56.7 shipped with it — the docstring called it "the same exposure in
        principle" and left it. It is not hypothetical. `information_schema`
        lists every schema the role can see, so with a store's tables present
        in `public` and the connection pointed at a fresh schema, the probe in
        `PeerState._schema_objects_missing` reported them PRESENT, skipped
        `create_sql`, and the first read then failed:

            psycopg.errors.UndefinedTable:
                relation "comms_blocks_rows" does not exist

        `current_schema()` is the correct scope because it is where an
        unqualified `CREATE TABLE` actually lands. Asking "are the objects in
        the schema I would create them in?" makes the probe and the creator
        agree; asking "does this name exist anywhere?" does not.
        """
        escaped = table.replace("'", "''")
        return (
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_name = '{escaped}' AND table_schema = current_schema()"
        )

    def column_definitions_sql(self, table: str) -> str:
        """Physical column definitions in the active PostgreSQL schema."""
        escaped = table.replace("'", "''")
        return (
            "SELECT column_name, udt_name, is_nullable "
            "FROM information_schema.columns "
            f"WHERE table_name = '{escaped}' AND table_schema = current_schema() "
            "ORDER BY ordinal_position"
        )

    def physical_kind(self, definition: Any) -> FieldKind | None:
        """Classify PostgreSQL's stable underlying type name."""
        return _UDT_KINDS.get(str(definition["udt_name"]))

    def indexes_sql(self, table: str) -> str:
        """Existing index names from ``pg_indexes``, in THIS schema.

        Returns zero rows for a table that does not exist, matching
        :meth:`columns_sql`, and scoped to `current_schema()` for the same
        reason — `pg_indexes` spans every schema, so an index of the same name
        on a same-named table elsewhere would otherwise read as this one's.
        """
        escaped = table.replace("'", "''")
        return (
            f"SELECT indexname FROM pg_indexes WHERE tablename = '{escaped}' "
            "AND schemaname = current_schema()"
        )

    def upsert_sql(self, table: str, columns: Sequence[str], key: str) -> str:
        """``INSERT ... ON CONFLICT (key) DO UPDATE``."""
        column_list = ", ".join(self.quote(c) for c in columns)
        updates = ", ".join(
            f"{self.quote(c)} = EXCLUDED.{self.quote(c)}" for c in columns if c != key
        )
        return (
            f"INSERT INTO {self.quote(table)} ({column_list}) "
            f"VALUES ({self.placeholders(len(columns))}) "
            f"ON CONFLICT ({self.quote(key)}) DO UPDATE SET {updates}"
        )

    # -- query fragments --------------------------------------------------
    def text_vector_sql(self, schema: Schema) -> str:
        """``to_tsvector(<config>, coalesce(a,'') || ' ' || coalesce(b,''))``.

        THE TWO-ARGUMENT FORM IS LOAD-BEARING. ``to_tsvector(text)`` reads
        ``default_text_search_config`` at call time, which makes it STABLE
        rather than IMMUTABLE, and PostgreSQL refuses to index a non-
        immutable expression. Naming the configuration is what lets the
        index exist at all — and it also stops one session's search finding
        rows another session's cannot, which a session-settable analyser
        would allow.

        ``coalesce`` because concatenating a NULL yields NULL: one absent
        readme would otherwise empty a row's entire search vector, and the
        row would silently stop matching on its title too.

        JSON columns are cast to text rather than passed to the ``jsonb``
        overload. The overload indexes VALUES and drops keys, which is the
        right call for a document with meaningful field names and the wrong
        one for the arrays this is mostly used on; the cast gives a stable,
        obviously-immutable rendering that tokenises the same way a text
        column does.
        """
        if not schema.text_search:
            raise StoreTargetError(
                f"Schema {schema.name!r} declares no text_search fields, so "
                "there is no expression to build. Declare them on "
                "Schema.build(...)."
            )
        parts = []
        for name in schema.text_search:
            column = self.quote(name)
            expression = (
                f"{column}::text"
                if schema.fields[name].kind is FieldKind.JSON
                else column
            )
            parts.append(f"coalesce({expression}, '')")
        joined = " || ' ' || ".join(parts)
        return f"to_tsvector('{schema.text_config}', {joined})"

    def text_match_sql(self, schema: Schema, placeholder: str) -> str:
        """``<vector> @@ websearch_to_tsquery(<config>, %s)``.

        ``websearch_to_tsquery`` rather than ``to_tsquery`` because the text
        arriving here came from a person, not from a program: it ANDs bare
        words, honours ``"quoted phrases"``, reads ``or`` as a disjunction
        and ``-`` as a negation, and — the part that matters — it NEVER
        raises on malformed input. ``to_tsquery`` rejects an unbalanced
        quote with a syntax error, which would turn a half-typed search box
        into a stack trace.
        """
        return (
            f"{self.text_vector_sql(schema)} @@ "
            f"websearch_to_tsquery('{schema.text_config}', {placeholder})"
        )

    def json_contains_sql(self, column: str, placeholder: str) -> str:
        """``<column> @> %s::jsonb`` — real containment, not a substring."""
        return f"{column} @> {placeholder}::jsonb"

    def text_index_specs(self, schema: Schema) -> list[tuple[str, str, str]]:
        """A GIN index on the exact expression :meth:`text_match_sql` uses.

        Without it every full-text query recomputes ``to_tsvector`` for
        every row — correct, and linear in the table. With it the same
        query is an index lookup. The expression comes from
        :meth:`text_vector_sql` rather than being written out again here,
        because a copy would eventually differ and a differing expression
        index is one the planner silently declines to use.
        """
        if not schema.text_search:
            return []
        rows = self.rows_table(schema)
        index = f"{rows}_text_idx"
        ddl = (
            f"CREATE INDEX IF NOT EXISTS {self.quote(index)} "
            f"ON {self.quote(rows)} USING GIN ({self.text_vector_sql(schema)})"
        )
        return [(index, rows, ddl)]

    def system_identifier(self, connection: Any, target: StoreTarget) -> tuple:
        """``pg:<cluster system_identifier>/<database>`` — instance AND database.

        Postgres mints the cluster's ``system_identifier`` at ``initdb`` and
        it identifies the INSTALLATION, not the database, the connection or
        the address. Two DSNs reaching one cluster — a socket and a TCP port,
        a tunnel and a direct connection — return the same value, which is
        the property that makes it usable: it distinguishes instances without
        reporting a fork every time somebody connects by a different route.

        It also survives what a stored uuid does not. A ``pg_dump`` restored
        into a second cluster carries the store's own tables verbatim,
        ``store_uuid`` included, and reports a DIFFERENT system identifier —
        which is the 2026-08-11 case, and the one this exists to name.

        WHY ``current_database()`` IS PART OF IT
        ----------------------------------------
        The cluster id ALONE is too coarse, and the gap is not theoretical:
        restore that same ``pg_dump`` into a second database on the SAME
        cluster and both halves report one cluster id and one ``store_uuid``
        — the uuid because it was copied, the cluster id because it genuinely
        is one installation. The pair then certifies SAME while the two
        databases accept writes independently and diverge. That is the
        original failure with a shorter blast radius, and certifying it would
        be worse than not checking, because the check would be believed.

        The database name closes it because it is engine-LOCAL: it is asked
        of the serving system rather than parsed from configuration, and
        every route into one database returns the same answer.

        WHY NOT THE RESOLVED PATH / DSN
        -------------------------------
        Proposed, and declined — it is wrong in the direction that matters.
        An address is a ROUTE, not an identity: a socket path, a TCP port and
        an SSH tunnel routinely name the SAME database, so keying on the
        address reports a fork between two views of one store every time
        anyone connects differently. A false fork alarm is worse than no
        alarm, because it trains its readers to ignore it and then the true
        one goes unread too. ``current_database()`` is the part of "where"
        that is a NAME rather than a route, which is exactly the part that
        belongs in an identity.

        Returns UNKNOWN with the driver's own message when the role may not
        read the cluster id. ``pg_control_system()`` is superuser-only by
        default and the fleet's roles are not superusers, so this branch is
        the EXPECTED one on an ungranted cluster, not an exotic failure. The
        database name is NOT substituted in that case: a database name alone
        does not distinguish two clusters that both host ``scitex``, and
        answering with the half we happen to have would certify sameness from
        a discriminator that cannot support it. The remedy — ``GRANT EXECUTE
        ON FUNCTION pg_control_system() TO <role>``, or ``pg_monitor``
        membership — is carried in the identity error rather than here, where
        the caller would not see it.
        """
        from .._identity import UNKNOWN_SYSTEM

        try:
            found = connection.execute(self.IDENTITY_SQL).fetchone()
        except Exception as exc:
            # The failed statement aborts the surrounding transaction on
            # Postgres; roll back so an identity probe cannot poison the
            # caller's connection. Autocommit makes this a no-op, but this
            # dialect must not assume the connection it was handed is one.
            try:
                connection.rollback()
            except Exception:  # pragma: no cover - best effort cleanup
                pass
            return (UNKNOWN_SYSTEM, f"pg_control_system() unreadable: {exc}")
        if found is None:  # pragma: no cover - the function returns one row
            return (UNKNOWN_SYSTEM, "pg_control_system() returned no row")
        if hasattr(found, "keys"):
            value, database = found["sid"], found["db"]
        else:
            value, database = found[0], found[1]
        return (
            self.format_instance_id(value, database),
            "pg_control_system() + current_database()",
        )

    #: The statement behind :meth:`system_identifier`. Named rather than
    #: inlined so the discriminator's SHAPE is assertable without a live
    #: cluster: the defect it fixes was a MISSING COLUMN, and a test that
    #: can only run where Postgres happens to be up would not have caught it
    #: on the machine where it was written.
    IDENTITY_SQL: Final[str] = (
        "SELECT system_identifier::text AS sid, current_database() AS db "
        "FROM pg_control_system()"
    )

    @staticmethod
    def format_instance_id(system_identifier: Any, database: Any) -> str:
        """Assemble the instance half of a :class:`~.._identity.StoreIdentity`.

        Both parts are required and neither is optional-with-a-default: the
        cluster id alone cannot separate two databases on one cluster, and
        the database name alone cannot separate two clusters that both host
        ``scitex``. A discriminator built from half of this pair certifies
        sameness it cannot support.
        """
        return f"pg:{system_identifier}/{database}"

    # -- concurrency -----------------------------------------------------
    def unalterable_tables(
        self, connection: Any, tables: Sequence[str]
    ) -> list[tuple[str, str]]:
        """Existing tables in ``current_schema()`` whose owner this role is not.

        ``ALTER TABLE`` and ``CREATE INDEX`` require the privileges OF the
        owner: being the owner, a member that inherits it, or a superuser --
        exactly what ``pg_has_role(current_user, owner, 'USAGE')`` answers.
        SELECT/INSERT/UPDATE grants never confer it.
        """
        if not tables:
            return []
        found = connection.execute(
            "SELECT c.relname AS table_name, "
            "pg_get_userbyid(c.relowner) AS owner, "
            "pg_has_role(current_user, c.relowner, 'USAGE') AS can_alter "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') "
            "AND c.relname = ANY(%s) ORDER BY c.relname",
            (list(tables),),
        ).fetchall()
        return [
            (str(row["table_name"]), str(row["owner"]))
            for row in found
            if not row["can_alter"]
        ]

    def current_role(self, connection: Any) -> str:
        row = connection.execute("SELECT current_user AS role").fetchone()
        return str(row["role"])

    def is_unique_violation(self, exc: BaseException) -> bool:
        try:
            from psycopg.errors import UniqueViolation
        except ImportError:  # pragma: no cover - connect() already needed psycopg
            return False
        return isinstance(exc, UniqueViolation)

    @contextmanager
    def schema_lock(self, connection: Any, schema: Schema) -> Iterator[None]:
        """A transaction advisory lock for this physical schema and store.

        Transaction scope matters even on an autocommit connection. A client
        interrupted after a session lock is acquired can leave the server
        session alive until TCP keepalive notices; every constructor then
        waits behind work that no longer exists. Psycopg's explicit
        transaction makes PostgreSQL release this lock on success, failure or
        disconnect and makes the additive DDL atomic with its post-observation.

        ``current_schema()`` is part of the key. Test stores and tenant stores
        deliberately use the same table names in separate PostgreSQL schemas;
        they do not touch the same physical objects and must not block each
        other. Hash collisions merely serialize two harmless migrations.
        """
        key = self.oplog_table(schema)
        timeout_ms = schema_lock_timeout_ms()
        try:
            with connection.transaction():
                # BOUNDED, never forever (scitex-clew P0, 2026-11-29): a
                # session holding this advisory lock, or a lock the DDL
                # below needs, used to block every constructor
                # indefinitely -- and with scitex-clew that meant every
                # ``stx.io.save``. ``set_config(..., true)`` is
                # transaction-local, so the caller's session setting is
                # untouched once this transaction ends.
                connection.execute(
                    "SELECT set_config('lock_timeout', %s, true)",
                    (f"{timeout_ms}ms",),
                )
                connection.execute(
                    "SELECT pg_advisory_xact_lock("
                    "hashtext(current_schema() || ':' || %s))",
                    (key,),
                )
                yield
        except Exception as exc:
            if not _is_lock_timeout(exc):
                raise
            from .._errors import SchemaLockTimeoutError

            raise SchemaLockTimeoutError(
                f"Store {schema.name!r}: waited more than {timeout_ms} ms for the "
                f"schema lock or a DDL lock ({_blocking_detail(connection)}). "
                "Another session is holding it -- often a transaction left open "
                "on a store table. Raise SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S only "
                "if a legitimate migration needs longer."
            ) from exc

    def open_deadline(
        self, connection: Any, schema: Schema, seconds: float
    ) -> Iterator[None]:
        """Cancel the open's running statement at ``seconds``; see ._postgres_bounds."""
        return _open_deadline(connection, schema.name, seconds)

    def to_db_bool(self, value: bool) -> Any:
        return bool(value)

    def from_db_bool(self, value: Any) -> bool:
        return bool(value)


# EOF
