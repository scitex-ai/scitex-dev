#!/usr/bin/env python3
"""What a deployed store lacks relative to its declaration, read-only.

One observation shared by two callers that must agree on it:

* :class:`~._open.SchemaOpening` -- a runtime open. When something is
  missing and the opening role may not alter the tables, the open refuses
  with :class:`~._errors.StoreSchemaOutdatedError` BEFORE any DDL is sent.
* :func:`~._migrate.migrate_store` -- the explicit owner-side migration,
  which reports the same drift (and, unless ``dry_run``, applies it).

Every query here is a catalogue read scoped to ``current_schema()``, the
schema an unqualified DDL statement would touch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import scitex_logging as slogging

from ._policy import Schema

__all__ = [
    "SchemaDrift",
    "indexes_to_do_without",
    "observe_schema_drift",
    "refuse_hidden_tables",
    "refuse_unowned_drift",
]

_logger = slogging.getLogger(__name__)

#: ``(database, schema, table, indexes)`` this process has already warned about.
_WARNED: set[tuple] = set()


@dataclass(frozen=True, slots=True)
class SchemaDrift:
    """The declared objects a deployed store does not physically have.

    ``rows_exist`` False means the store was never created here: that is a
    provisioning question, not a drift one, and the other fields are empty.

    ``hidden_tables`` holds ``(table, owner)`` of tables that do exist, but on
    which this role has no right. With one of them, nothing is known about the
    store, so ``rows_exist`` False then does not mean absent.
    """

    table: str
    rows_exist: bool
    missing_fields: tuple[str, ...] = ()
    missing_columns: tuple[str, ...] = ()
    missing_tables: tuple[str, ...] = ()
    missing_indexes: tuple[str, ...] = ()
    hidden_tables: tuple[tuple[str, str], ...] = ()

    @property
    def current(self) -> bool:
        """True when nothing declared is missing (and the store exists)."""
        return self.rows_exist and not (
            self.missing_fields
            or self.missing_columns
            or self.missing_tables
            or self.missing_indexes
            or self.hidden_tables
        )

    @property
    def only_indexes(self) -> bool:
        """True when indexes are missing and nothing else is.

        Every index of a store is a plain one (``CREATE INDEX``, never
        UNIQUE), so without it a search is slower and its answer the same.
        """
        return bool(self.rows_exist and self.missing_indexes) and not (
            self.missing_fields
            or self.missing_columns
            or self.missing_tables
            or self.hidden_tables
        )

    def describe(self) -> str:
        """One human line naming every missing object."""
        parts = []
        if self.missing_fields:
            parts.append(f"declared field(s) {list(self.missing_fields)}")
        if self.missing_columns:
            parts.append(f"system column(s) {list(self.missing_columns)}")
        if self.missing_tables:
            parts.append(f"table(s) {list(self.missing_tables)}")
        if self.missing_indexes:
            parts.append(f"index(es) {list(self.missing_indexes)}")
        if self.hidden_tables:
            names = [table for table, _owner in self.hidden_tables]
            parts.append(f"any right on table(s) {names}")
        return ", ".join(parts) or "nothing"


def _first_values(connection: Any, sql: str) -> set[str]:
    return {
        str(row[next(iter(row.keys()))] if hasattr(row, "keys") else row[0])
        for row in connection.execute(sql).fetchall()
    }


def observe_schema_drift(connection: Any, dialect: Any, schema: Schema) -> SchemaDrift:
    """Read which declared fields, columns, tables and indexes are absent."""
    table = dialect.rows_table(schema)
    physical = _first_values(connection, dialect.columns_sql(table))
    unseen = [
        name
        for name in dialect.schema_tables(schema)
        if not _first_values(connection, dialect.columns_sql(name))
    ]
    hidden = tuple(dialect.hidden_tables(connection, unseen))
    if not physical:
        return SchemaDrift(table=table, rows_exist=False, hidden_tables=hidden)
    missing_fields = tuple(name for name in schema.fields if name not in physical)
    owner_of = dict(hidden)
    missing_tables = tuple(name for name in unseen if name not in owner_of)
    missing_columns = []
    for owner_table, column, _type, _default in dialect.additive_columns(schema):
        present = _first_values(connection, dialect.columns_sql(owner_table))
        if present and column not in present:
            missing_columns.append(f"{owner_table}.{column}")
    wanted: dict[str, set[str]] = {}
    for index, owner_table, _column in dialect.index_specs(schema):
        wanted.setdefault(owner_table, set()).add(index)
    for index, owner_table, _ddl in dialect.text_index_specs(schema):
        wanted.setdefault(owner_table, set()).add(index)
    missing_indexes = []
    for owner_table, names in wanted.items():
        if owner_table in unseen:
            continue
        present = _first_values(connection, dialect.indexes_sql(owner_table))
        missing_indexes.extend(sorted(names - present))
    return SchemaDrift(
        table=table,
        rows_exist=True,
        missing_fields=missing_fields,
        missing_columns=tuple(missing_columns),
        missing_tables=missing_tables,
        missing_indexes=tuple(missing_indexes),
        hidden_tables=hidden,
    )


def refuse_hidden_tables(
    connection: Any, dialect: Any, schema: Schema, drift: SchemaDrift, advice: str
) -> None:
    """Raise when the store has tables that this role may not even see.

    They look absent to every column probe. Calling the store absent would send
    the reader to create what is there already.
    """
    if not drift.hidden_tables:
        return
    from ._errors import StoreProvisionError

    tables = ", ".join(
        f"{table} (owner {owner})" for table, owner in drift.hidden_tables
    )
    raise StoreProvisionError(
        f"Store {schema.name!r} is there, but the role "
        f"{dialect.current_role(connection)!r} has no right on its table(s) "
        f"{tables}, so it could not be checked and was not changed. {advice}"
    )


def indexes_to_do_without(
    connection: Any, dialect: Any, schema: Schema, *, managed: bool
) -> tuple[str, ...]:
    """The missing indexes this role has to open the store without; usually none.

    Not empty only when indexes are ALL that is missing and the opener may not
    create them: it does not own the tables, or the database is ``managed``.
    Refusing would lock every such role out of a working store when a package
    declares one more index, until the owner has migrated it. An opener that
    may create them gets an empty answer, and creates them as before.

    Warns once per process and names what the owner has to run.
    """
    drift = observe_schema_drift(connection, dialect, schema)
    if not drift.only_indexes:
        return ()
    unowned = dialect.unalterable_tables(connection, dialect.schema_tables(schema))
    if not (unowned or managed):
        return ()
    place = next(
        iter(
            connection.execute(
                "SELECT current_database() || '/' || current_schema() AS place"
            )
            .fetchone()
            .values()
        )
    )
    seen = (place, drift.table, drift.missing_indexes)
    if seen not in _WARNED:
        _WARNED.add(seen)
        owners = sorted({owner for _table, owner in unowned}) or ["the store's owner"]
        _logger.warning(
            f"Store {schema.name!r} ({place}) lacks {drift.describe()}: searches "
            "work but read the whole table. The role "
            f"{dialect.current_role(connection)!r} may not add them; "
            f"{', '.join(owners)} can, once, with `scitex-dev store migrate --dsn "
            "<owner-dsn> --schema <module>:<SCHEMA> [--owner-role <owner>]`."
        )
    return drift.missing_indexes


def refuse_unowned_drift(connection: Any, dialect: Any, schema: Schema) -> None:
    """Raise before DDL when the opener cannot apply a deployed store's drift.

    A store that does not exist yet is left to the creation path (and its
    managed-database refusal). A store that exists, lacks something, and whose
    tables this role does not own gets
    :class:`~._errors.StoreSchemaOutdatedError` naming what is missing, who
    owns it and the owner-side command -- never an ``ALTER TABLE`` that the
    server would reject with ``must be owner of table``.
    """
    drift = observe_schema_drift(connection, dialect, schema)
    refuse_hidden_tables(
        connection,
        dialect,
        schema,
        drift,
        "Open it with the login it was provisioned for, or let the owner grant "
        "this role SELECT, INSERT and UPDATE. There is nothing to create.",
    )
    if drift.current or not drift.rows_exist:
        return
    unowned = dialect.unalterable_tables(
        connection,
        [
            name
            for name in dialect.schema_tables(schema)
            if name not in drift.missing_tables
        ],
    )
    if not unowned:
        return
    from ._errors import StoreSchemaOutdatedError

    current_user = dialect.current_role(connection)
    owners = ", ".join(f"{table} (owner {owner})" for table, owner in unowned)
    raise StoreSchemaOutdatedError(
        f"Store {schema.name!r} is older than its declaration: missing "
        f"{drift.describe()}. The opening role {current_user!r} does not own "
        f"{owners}, so the store was NOT altered (runtime opens never run "
        "DDL as a non-owner). Apply the change once as the table owner: "
        "scitex_dev.store.migrate_store(target, schema[, namespace=..., "
        "owner_role=...]) or `scitex-dev store migrate --dsn <owner-dsn> "
        "--schema <module>:<SCHEMA> [--owner-role <owner>] [--all-namespaces]`; "
        "then open again.",
        schema_name=schema.name,
        table=drift.table,
        missing_fields=drift.missing_fields,
        missing_columns=drift.missing_columns,
        missing_objects=bool(drift.missing_tables or drift.missing_indexes),
        owners=tuple(unowned),
        current_user=current_user,
    )


# EOF
