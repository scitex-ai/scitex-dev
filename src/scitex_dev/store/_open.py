#!/usr/bin/env python3
"""How a :class:`~._store.Store` brings its schema up on open.

Split out of ``_store.py``: opening is setup that runs once per instance and
changes for different reasons than the record path (bounds, migration,
provisioning), and it had grown past the file's size limit.

TWO PATHS, chosen by a read-only probe:

fast path (the store is already current)
    Every table, index, declared field and additive column is present. The
    open then READS the catalogue once and returns -- no transaction, no
    advisory lock, no DDL. Steady-state opens therefore never queue behind a
    session that is migrating the same store, which previously serialised
    every opener on the advisory lock even when there was nothing to do.

migration path (anything is missing)
    First a read-only ownership gate: when the store's tables EXIST and this
    role does not own them, the open raises
    :class:`~._errors.StoreSchemaOutdatedError` without sending any DDL --
    the owner applies the change with :func:`~._migrate.migrate_store`.
    Otherwise the original behaviour: under the dialect's transaction-scoped
    schema lock (bounded by ``lock_timeout``), re-probe, refuse on a managed
    database, create, evolve and migrate.

BOTH run inside the dialect's :meth:`~._dialect.Dialect.open_deadline`, so
the whole open -- probes included -- is cancelled once ``open_timeout`` /
``SCITEX_STORE_OPEN_TIMEOUT_S`` elapses. A lock bound alone did not keep
``stx.io.save`` from hanging (scitex-python CI, 2026-12-02); see
``_dialect/_postgres_bounds.py``.
"""

from __future__ import annotations

import inspect
from typing import Any

from ._dialect._postgres_bounds import store_open_timeout_s
from ._policy import Schema
from ._schema_drift import indexes_to_do_without, refuse_unowned_drift
from ._target import StoreTarget

__all__ = ["SchemaOpening"]


class SchemaOpening:
    """Mixin: the open-time schema setup of :class:`~._store.Store`."""

    dialect: Any
    schema: Schema
    _connection: Any
    #: Declared indexes this store was opened without (see ``_schema_drift``).
    missing_indexes: tuple[str, ...] = ()

    def _connect_and_open(
        self, target: StoreTarget, schema: Schema, open_timeout: float | None
    ) -> None:
        """Connect, then bring ``schema`` up, all within the open deadline."""
        seconds = store_open_timeout_s(open_timeout)
        # Only a connect() that declares ``timeout`` receives it: a dialect
        # subclass (or a federation plugin) may override connect(target).
        if "timeout" in inspect.signature(self.dialect.connect).parameters:
            self._connection = self.dialect.connect(target, timeout=seconds)
        else:
            self._connection = self.dialect.connect(target)
        try:
            with self.dialect.open_deadline(self._connection, schema, seconds):
                if self._schema_is_current(schema):
                    # Observes and validates only: nothing is missing, so
                    # this adds no column (type drift still raises).
                    self.schema_evolution = self._ensure_declared_fields_locked()
                elif missing := self._indexes_to_do_without(target, schema):
                    self.missing_indexes = missing
                    self.schema_evolution = self._ensure_declared_fields_locked()
                else:
                    # A deployed store this role does not own is never
                    # altered at runtime: refuse, typed, before any DDL.
                    refuse_unowned_drift(self._connection, self.dialect, schema)
                    self._migrate_schema(target, schema)
        except BaseException:
            # An explicit schema refusal is a normal launch-gate result, and a
            # timeout must not strand its connection either: never leave one
            # server connection behind per retry.
            self._connection.close()
            raise

    def _indexes_to_do_without(
        self, target: StoreTarget, schema: Schema
    ) -> tuple[str, ...]:
        """Missing indexes this role may not create; empty: go on as usual."""
        managed = False
        if target.backend.value == "postgres":
            from ._provision import requires_privileged_provisioning

            managed = requires_privileged_provisioning(self._connection)
        return indexes_to_do_without(
            self._connection, self.dialect, schema, managed=managed
        )

    def _schema_is_current(self, schema: Schema) -> bool:
        """Read-only: is every object, field and additive column present?

        Conservative -- any doubt answers False and the locked migration
        path runs exactly as before. It only ever SKIPS a transaction that
        would have changed nothing.
        """
        definitions = self._connection.execute(
            self.dialect.column_definitions_sql(self.dialect.rows_table(schema))
        ).fetchall()
        physical = {str(row["column_name"]) for row in definitions}
        if not physical or any(name not in physical for name in schema.fields):
            return False
        if self._schema_objects_missing(schema):
            return False
        for table, column, _type, _default in self.dialect.additive_columns(schema):
            if column not in self._first_column_values(self.dialect.columns_sql(table)):
                return False
        return True

    def _migrate_schema(self, target: StoreTarget, schema: Schema) -> None:
        """Create / evolve / migrate under the dialect's schema lock.

        Under the lock because CREATE TABLE IF NOT EXISTS is not
        concurrency-safe on Postgres, and neither is the additive ALTER (see
        Dialect.schema_lock). Eight agents constructing a Store for one
        schema at once is a normal relaunch, not an edge case.
        """
        with self.dialect.schema_lock(self._connection, schema):
            rows_table = self.dialect.rows_table(schema)
            rows_exist = bool(
                self._first_column_values(self.dialect.columns_sql(rows_table))
            )
            schema_objects_missing = self._schema_objects_missing(schema)
            if target.backend.value == "postgres":
                from ._provision import managed_store_needs_provisioning

                if managed_store_needs_provisioning(
                    self._connection,
                    self.dialect,
                    schema,
                    rows_exist=rows_exist,
                    schema_objects_missing=schema_objects_missing,
                ):
                    from ._errors import StoreProvisionError

                    raise StoreProvisionError(
                        f"Store {schema.name!r} needs PostgreSQL DDL, but this "
                        "database declares the managed scitex_store_owner / "
                        "scitex_rw contract. Application Store() calls must not "
                        "create or repair shared tables under their login role. "
                        "Run provision_store_acl(target, schema) through the "
                        "authorized migration identity, then retry Store()."
                    )
            # On a deployed store, package fields precede index repair:
            # create_sql may include an index for a newly declared field.
            if rows_exist:
                self.schema_evolution = self._ensure_declared_fields_locked()
            # IF NOT EXISTS still requires ownership on PostgreSQL. Probe
            # first so a DML-only role can open a complete existing store.
            if schema_objects_missing:
                for statement in self.dialect.create_sql(schema):
                    self._connection.execute(statement)
            self._apply_additive_migrations(schema)
            if not rows_exist:
                self.schema_evolution = self._ensure_declared_fields_locked()


# EOF
