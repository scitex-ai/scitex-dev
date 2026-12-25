#!/usr/bin/env python3
"""The explicit, owner-side schema migration for deployed stores.

WHY THIS EXISTS. A package that declares a new field (scitex-clew 0.55 added
``claims_rows.source_references``) used to have that column added by the
next ``Store()`` open, as whoever opened it. Hub tenant stores are opened by
least-privilege logins (SELECT/INSERT/UPDATE) while a separate NOLOGIN role
owns the tables, so every existing project's store failed to open with
``InsufficientPrivilege: must be owner of table claims_rows``.

Runtime opens now never run DDL on a store they do not own: they raise
:class:`~._errors.StoreSchemaOutdatedError`. This module is the other half:
the provisioning/deploy step runs :func:`migrate_store` (CLI:
``scitex-dev store migrate``) as the owner, once per release, and every
login then opens the store normally.

WHAT IT CHANGES. Exactly what a runtime open by the owner would: missing
optional declared fields (nullable ``ALTER TABLE ... ADD COLUMN``; a hide
flag is backfilled from ``_hidden``), missing system columns and missing
indexes. It never creates a store's TABLES: a fresh store needs grants and,
for a tenant, row-level security, which only the provisioning functions
(:func:`~._provision.provision_store_acl`,
:func:`~._tenant_provision.provision_tenant_store`) set up. Identity or
required fields and retyped columns are refused as at runtime.

All DDL for one store runs in one transaction under the same advisory key
runtime opens use, followed by a second catalogue read; a failure rolls the
whole store back. It waits at most 2 s for a lock, or as long as
``SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S`` says: while it waits, every reader of
the table waits behind it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ._dialect._postgres_bounds import MIGRATION_LOCK_TIMEOUT_S
from ._errors import StoreAbsentError, StoreError, StoreProvisionError
from ._policy import Schema
from ._schema_drift import SchemaDrift, observe_schema_drift, refuse_hidden_tables
from ._schema_evolution import SchemaEvolution
from ._target import StoreTarget

__all__ = [
    "StoreMigrationResult",
    "migrate_store",
    "migrate_stores",
    "store_namespaces",
]


@dataclass(frozen=True, slots=True)
class StoreMigrationResult:
    """What one store lacked and whether this call applied it.

    ``before`` is the drift observed under the lock; ``applied`` is True
    only when DDL ran and the post-observation found nothing missing.
    ``error`` is set (and nothing applied) when :func:`migrate_stores`
    recorded a per-store failure instead of raising. ``absent`` is True when
    it found no tables of the store there, which is not a failure: a deployment
    does not use every store that a package declares.
    """

    schema: str
    namespace: str
    before: SchemaDrift
    applied: bool
    dry_run: bool = False
    error: str = ""
    absent: bool = False

    @property
    def ok(self) -> bool:
        return not self.error

    def describe(self) -> str:
        where = f"{self.schema} in {self.namespace}"
        if self.error:
            return f"FAILED   {where}: {self.error}"
        if self.absent:
            return f"absent   {where}: it has no tables there, nothing to migrate"
        if self.before.current:
            return f"current  {where}"
        verb = "would add" if self.dry_run else "added"
        return f"migrated {where}: {verb} {self.before.describe()}"


def _dialect(target: StoreTarget) -> Any:
    from ._dialect import get_dialect

    return get_dialect(target.backend)


def _value(row: Any) -> Any:
    return row[next(iter(row.keys()))] if hasattr(row, "keys") else row[0]


def store_namespaces(target: StoreTarget, schema: Schema) -> tuple[str, ...]:
    """Every PostgreSQL schema (namespace) holding ``schema``'s rows table.

    The hub keeps one namespace per tenant; this is how a deploy step finds
    them all without a second registry that could drift from the database.
    """
    dialect = _dialect(target)
    connection = dialect.connect(target)
    try:
        found = connection.execute(
            "SELECT n.nspname AS namespace FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = %s AND c.relkind IN ('r', 'p') ORDER BY 1",
            (dialect.rows_table(schema),),
        ).fetchall()
    finally:
        connection.close()
    return tuple(str(_value(row)) for row in found)


def _sql(template: str, identifier: str) -> Any:
    """``template`` with one safely quoted identifier (role / namespace)."""
    from psycopg import sql

    return sql.SQL(template).format(sql.Identifier(identifier))


def _apply(connection: Any, dialect: Any, schema: Schema, drift: SchemaDrift) -> None:
    """Apply ``drift`` as the owner; same order as a runtime owner open."""
    evolution = SchemaEvolution()
    evolution.dialect = dialect
    evolution.schema = schema
    evolution._connection = connection
    # Fields first: create_sql may index a newly declared field.
    evolution._ensure_declared_fields_locked()
    if drift.missing_indexes:
        # Every table exists (checked by the caller), so the CREATE TABLE IF
        # NOT EXISTS statements are no-ops for the owner; only the missing
        # indexes are built.
        for statement in dialect.create_sql(schema):
            connection.execute(statement)
    for table, column, coltype, default in dialect.additive_columns(schema):
        present = {
            str(_value(row))
            for row in connection.execute(dialect.columns_sql(table)).fetchall()
        }
        if present and column not in present:
            connection.execute(dialect.add_column_sql(table, column, coltype, default))


def migrate_store(
    target: StoreTarget,
    schema: Schema,
    *,
    namespace: str | None = None,
    owner_role: str | None = None,
    dry_run: bool = False,
) -> StoreMigrationResult:
    """Bring one deployed store up to ``schema``, as its owner.

    Parameters
    ----------
    target : StoreTarget
        A connection whose role owns the store's tables, or may ``SET ROLE``
        to ``owner_role``. Never a tenant/runtime login.
    schema : Schema
        The package's current declaration.
    namespace : str, optional
        PostgreSQL schema holding the store (a hub tenant namespace). Default:
        the connection's ``current_schema()``.
    owner_role : str, optional
        Role to act as for the DDL (``SET LOCAL ROLE``), e.g. the hub's
        NOLOGIN ``scitex_cloud_owner`` that the provisioner is a member of.
    dry_run : bool
        Observe and report the drift; change nothing.

    Returns
    -------
    StoreMigrationResult

    Raises
    ------
    StoreProvisionError
        The store does not exist there (:class:`~._errors.StoreAbsentError`;
        provision it instead), some of its tables are missing, or the acting
        role does not own its tables or has no right on them.
    SchemaEvolutionError
        A missing field is an identity/required field, or a column's
        physical type disagrees with the declaration.
    """
    dialect = _dialect(target)
    connection = dialect.connect(target)
    try:
        with connection.transaction():
            if namespace is not None:
                exists = connection.execute(
                    "SELECT 1 FROM pg_namespace WHERE nspname = %s", (namespace,)
                ).fetchone()
                if exists is None:
                    raise StoreProvisionError(
                        f"Namespace {namespace!r} does not exist; nothing to "
                        f"migrate for store {schema.name!r}. Provision it first."
                    )
                connection.execute(_sql("SET LOCAL search_path TO {}", namespace))
            if owner_role is not None:
                connection.execute(_sql("SET LOCAL ROLE {}", owner_role))
            found = _value(connection.execute("SELECT current_schema()").fetchone())
            if found is None and namespace is not None:
                raise StoreProvisionError(
                    f"Store {schema.name!r}: the role "
                    f"{dialect.current_role(connection)!r} may not use the namespace "
                    f"{namespace!r}, so nothing in it could be checked. Run the "
                    "migration as the owner, or pass owner_role= (CLI: --owner-role)."
                )
            where = str(found)
            with dialect.schema_lock(connection, schema, MIGRATION_LOCK_TIMEOUT_S):
                drift = observe_schema_drift(connection, dialect, schema)
                refuse_hidden_tables(
                    connection,
                    dialect,
                    schema,
                    drift,
                    "Run the migration as the owner, or pass owner_role= "
                    "(CLI: --owner-role) naming the owner this login may SET ROLE to.",
                )
                if not drift.rows_exist:
                    raise StoreAbsentError(
                        f"Store {schema.name!r} does not exist in {where!r}; "
                        "migrate_store only evolves deployed stores. Create it "
                        "with provision_store_acl() or provision_tenant_store()."
                    )
                if drift.missing_tables:
                    raise StoreProvisionError(
                        f"Store {schema.name!r} in {where!r} is missing "
                        f"table(s) {list(drift.missing_tables)}. New tables need "
                        "grants (and, for a tenant, row-level security); repair "
                        "them through provisioning, not migration."
                    )
                result = StoreMigrationResult(
                    schema=schema.name,
                    namespace=where,
                    before=drift,
                    applied=False,
                    dry_run=dry_run,
                )
                if drift.current or dry_run:
                    return result
                unowned = dialect.unalterable_tables(
                    connection, dialect.schema_tables(schema)
                )
                if unowned:
                    acting = dialect.current_role(connection)
                    raise StoreProvisionError(
                        f"Role {acting!r} cannot alter "
                        + ", ".join(f"{t} (owner {o})" for t, o in unowned)
                        + f" in {where!r}. Run the migration as the owner, or "
                        "pass owner_role= (CLI: --owner-role) naming the owner "
                        "this login may SET ROLE to."
                    )
                _apply(connection, dialect, schema, drift)
                after = observe_schema_drift(connection, dialect, schema)
                if not after.current:
                    raise StoreProvisionError(
                        f"Migration of {schema.name!r} in {where!r} ran but the "
                        f"catalogue still lacks {after.describe()}; rolled back."
                    )
        return StoreMigrationResult(
            schema=schema.name, namespace=where, before=drift, applied=True
        )
    except StoreError:
        raise
    except Exception as exc:
        raise StoreProvisionError(
            f"Could not migrate store {schema.name!r}"
            + (f" in {namespace!r}" if namespace else "")
            + f": {type(exc).__name__}: {exc}. Nothing was changed (the "
            "transaction rolled back). Run it through the owner/migration "
            "identity, never a runtime login."
        ) from exc
    finally:
        connection.close()


def migrate_stores(
    target: StoreTarget,
    schemas: Iterable[Schema],
    *,
    namespaces: Sequence[str] | None = None,
    all_namespaces: bool = False,
    owner_role: str | None = None,
    dry_run: bool = False,
) -> list[StoreMigrationResult]:
    """:func:`migrate_store` for every schema across namespaces.

    ``all_namespaces`` migrates every namespace holding each schema's rows
    table (one per hub tenant); ``namespaces`` names them explicitly; with
    neither, the connection's own schema. A failing store is recorded in its
    result's ``error`` and the rest still run, so one broken tenant cannot
    block a deploy from migrating the others -- the caller decides what a
    failure means (the CLI exits non-zero). A store without tables there is
    recorded as ``absent``, not as a failure.
    """
    if all_namespaces and namespaces:
        raise StoreError("Pass namespaces or all_namespaces, not both.")
    results: list[StoreMigrationResult] = []
    for schema in schemas:
        if all_namespaces:
            selected: Sequence[str | None] = store_namespaces(target, schema)
        elif namespaces:
            selected = list(namespaces)
        else:
            selected = [None]
        for namespace in selected:
            try:
                results.append(
                    migrate_store(
                        target,
                        schema,
                        namespace=namespace,
                        owner_role=owner_role,
                        dry_run=dry_run,
                    )
                )
            except StoreError as exc:
                absent = isinstance(exc, StoreAbsentError)
                results.append(
                    StoreMigrationResult(
                        schema=schema.name,
                        namespace=namespace or "(current schema)",
                        before=SchemaDrift(table="", rows_exist=False),
                        applied=False,
                        dry_run=dry_run,
                        error="" if absent else str(exc),
                        absent=absent,
                    )
                )
    return results


# EOF
