"""A table the login may not see is hidden, not absent.

Real roles on a throwaway cluster. The store belongs to the administrator; the
stranger may log in and use the schema, and has no right on any table.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode
from uuid import uuid4

import pytest

psycopg = pytest.importorskip("psycopg")

from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from scitex_dev.store import (
    Store,
    StoreProvisionError,
    StoreTarget,
    WriterPolicy,
    migrate_store,
)
from scitex_dev.store._dialect._postgres import PostgresDialect
from scitex_dev.store._schema_drift import observe_schema_drift

from .conftest import BASE_DSN, scoped_dsn

OPTIONS = {"node": "drift", "writer_policy": WriterPolicy.MULTI_WRITER}


@pytest.fixture
def stranger(pg_schemas, card_schema):
    """``(admin connection, role name, namespace, the stranger's target)``."""
    namespace = pg_schemas("hidden")
    Store(
        StoreTarget.postgres(scoped_dsn(namespace), pkg="cards"), card_schema, **OPTIONS
    ).close()
    role = f"stranger_{uuid4().hex[:12]}"
    name = sql.Identifier(role)
    with psycopg.connect(BASE_DSN, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD 'x'").format(name))
        try:
            admin.execute(
                sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                    sql.Identifier(namespace), name
                )
            )
            login = conninfo_to_dict(BASE_DSN)
            login.update(user=role, password="x", options=f"-csearch_path={namespace}")
            database = login.pop("dbname", admin.info.dbname)
            yield (
                admin,
                role,
                namespace,
                StoreTarget.postgres(
                    f"postgresql:///{quote(database, safe='')}?{urlencode(login)}",
                    pkg="cards",
                ),
            )
        finally:
            admin.execute(sql.SQL("DROP OWNED BY {}").format(name))
            admin.execute(sql.SQL("DROP ROLE {}").format(name))


def _refusal(action) -> str:
    try:
        action()
    except StoreProvisionError as exc:
        return str(exc)
    raise AssertionError("nothing was refused")


def _drift(target, schema):
    dialect = PostgresDialect()
    connection = dialect.connect(target)
    try:
        return observe_schema_drift(connection, dialect, schema)
    finally:
        connection.close()


def test_the_migration_does_not_call_a_hidden_store_absent(stranger, card_schema):
    # Arrange
    _admin, _role, _namespace, target = stranger
    # Act
    message = _refusal(lambda: migrate_store(target, card_schema, dry_run=True))
    # Assert
    assert ("does not exist" in message, "has no right" in message) == (False, True)


def test_the_refusal_names_the_role_the_table_and_its_owner(stranger, card_schema):
    # Arrange
    admin, role, _namespace, target = stranger
    owner = admin.info.user
    # Act
    message = _refusal(lambda: migrate_store(target, card_schema))
    # Assert
    assert (repr(role) in message, f"cards_rows (owner {owner})" in message) == (
        True,
        True,
    )


def test_opening_a_hidden_store_does_not_ask_to_create_it(stranger, card_schema):
    # Arrange
    _admin, _role, _namespace, target = stranger
    # Act
    message = _refusal(lambda: Store(target, card_schema, **OPTIONS))
    # Assert
    assert "nothing to create" in message


def test_one_hidden_table_of_a_visible_store_is_not_called_missing(
    stranger, card_schema
):
    # Arrange
    admin, role, namespace, target = stranger
    admin.execute(
        sql.SQL("GRANT SELECT ON {}.cards_rows TO {}").format(
            sql.Identifier(namespace), sql.Identifier(role)
        )
    )
    # Act
    drift = _drift(target, card_schema)
    # Assert
    assert (drift.rows_exist, drift.missing_tables, drift.current) == (True, (), False)


def test_a_namespace_the_role_may_not_use_is_named(stranger, card_schema):
    # Arrange
    admin, role, namespace, target = stranger
    admin.execute(
        sql.SQL("REVOKE USAGE ON SCHEMA {} FROM {}").format(
            sql.Identifier(namespace), sql.Identifier(role)
        )
    )
    # Act
    message = _refusal(lambda: migrate_store(target, card_schema, namespace=namespace))
    # Assert
    assert f"may not use the namespace {namespace!r}" in message


def test_a_store_that_is_not_there_has_no_hidden_tables(pg_schemas, card_schema):
    # Arrange
    target = StoreTarget.postgres(scoped_dsn(pg_schemas("absent")), pkg="cards")
    # Act
    drift = _drift(target, card_schema)
    # Assert
    assert (drift.rows_exist, drift.hidden_tables) == (False, ())


# EOF
