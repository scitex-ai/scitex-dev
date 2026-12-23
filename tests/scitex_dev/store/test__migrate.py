#!/usr/bin/env python3
"""Runtime opens never run DDL as a non-owner; the owner migrates explicitly.

The shape is the hub's, on a throwaway cluster: a NOLOGIN owner role owns a
tenant namespace, and an unprivileged LOGIN holds SELECT/INSERT/UPDATE only
(``provision_tenant_store``). The package then declares a new optional field,
as scitex-clew 0.55 did with ``claims_rows.source_references``.
"""

from __future__ import annotations

import secrets
import sys
import textwrap
from contextlib import ExitStack
from urllib.parse import quote, urlencode
from uuid import uuid4

import psycopg
import pytest
from click.testing import CliRunner
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from scitex_dev.store import (
    ANY_REVISION,
    NEW_RECORD,
    FieldKind,
    FieldPolicy,
    FieldRole,
    MergeRule,
    Schema,
    Store,
    StoreProvisionError,
    StoreSchemaOutdatedError,
    StoreTarget,
    TenantScope,
    WriterPolicy,
    migrate_store,
    migrate_stores,
    open_tenant_store,
    provision_tenant_store,
)
from scitex_dev.store._dialect._postgres import PostgresDialect
from scitex_dev.store._provision import (
    DEFAULT_OWNER_ROLE,
    DEFAULT_WRITER_ROLE,
    provision_store_acl,
)
from scitex_dev.store.testing import ephemeral_cluster_dsn

from .conftest import BASE_DSN, scoped_dsn

_DDL_PREFIXES = ("ALTER", "CREATE", "DROP", 'UPDATE "')


def _evolved(schema: Schema) -> Schema:
    """``schema`` plus one optional DATA field, as a package release adds."""
    return Schema.build(
        schema.name,
        {
            **schema.fields,
            "summary": FieldPolicy(
                kind=FieldKind.TEXT,
                role=FieldRole.DATA,
                required=False,
                merge=MergeRule.LAST_WRITER_WINS,
                indexed=False,
            ),
        },
    )


class _Recording:
    """A real psycopg connection that also records every statement sent."""

    def __init__(self, connection, sent: list) -> None:
        self._connection = connection
        self._sent = sent

    def execute(self, statement, *args, **kwargs):
        self._sent.append(str(statement))
        return self._connection.execute(statement, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._connection, name)


class _RecordingDialect(PostgresDialect):
    def __init__(self) -> None:
        self.sent: list[str] = []

    def connect(self, target, *, timeout=None):
        return _Recording(super().connect(target, timeout=timeout), self.sent)


@pytest.fixture
def tenant(card_schema):
    """A provisioned tenant store, its restricted login target and owner."""
    scope = TenantScope(uuid4())
    owner = f"migrate_test_owner_{uuid4().hex[:12]}"
    password = secrets.token_urlsafe(32)
    with psycopg.connect(BASE_DSN, autocommit=True) as admin, ExitStack() as cleanup:
        if admin.info.port in {55432, 55433}:
            pytest.fail("These synthetic experiments refuse the managed store ports.")
        admin.execute(
            sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(owner))
        )
        cleanup.callback(
            admin.execute,
            sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(owner)),
        )
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(scope.principal), sql.Literal(password))
        )
        cleanup.callback(
            admin.execute,
            sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(scope.principal)),
        )
        cleanup.callback(
            admin.execute,
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(scope.namespace)
            ),
        )
        migration = StoreTarget.postgres(BASE_DSN, pkg="migrate_test")
        provision_tenant_store(migration, card_schema, scope, owner_role=owner)
        selected = conninfo_to_dict(BASE_DSN)
        selected.update(user=scope.principal, password=password)
        database = selected.pop("dbname", admin.info.dbname)
        login = StoreTarget.postgres(
            f"postgresql:///{quote(database, safe='')}?{urlencode(selected)}",
            pkg="migrate_test",
        )
        yield scope, owner, migration, login


def _open_restricted(login, schema, dialect=None) -> Store:
    return Store(
        login,
        schema,
        node="synthetic_web",
        writer_policy=WriterPolicy.MULTI_WRITER,
        dialect=dialect,
    )


def _columns(namespace: str) -> set[str]:
    with psycopg.connect(BASE_DSN) as connection:
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='cards_rows'",
            (namespace,),
        ).fetchall()
    return {row[0] for row in rows}


def test_restricted_open_of_an_outdated_store_raises_typed_error(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    # Act
    caught = None
    try:
        _open_restricted(login, _evolved(card_schema))
    except StoreSchemaOutdatedError as exc:
        caught = exc
    # Assert
    assert (caught is not None and caught.missing_fields) == ("summary",)


def test_restricted_open_of_an_outdated_store_sends_no_ddl(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    dialect = _RecordingDialect()
    # Act
    refused = False
    try:
        _open_restricted(login, _evolved(card_schema), dialect)
    except StoreSchemaOutdatedError:
        refused = True
    ddl = [s for s in dialect.sent if s.lstrip().upper().startswith(_DDL_PREFIXES)]
    # Assert
    assert (refused, len(dialect.sent) > 0, ddl) == (True, True, [])


def test_outdated_error_names_the_owner_and_the_migration_command(tenant, card_schema):
    # Arrange
    _scope, owner, _migration, login = tenant
    # Act
    message = ""
    try:
        _open_restricted(login, _evolved(card_schema))
    except StoreSchemaOutdatedError as exc:
        message = str(exc)
    # Assert
    assert (owner in message, "scitex-dev store migrate" in message) == (True, True)


def test_outdated_error_is_still_a_store_provision_error(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    evolved = _evolved(card_schema)
    # Act
    opening = _open_restricted
    # Assert
    with pytest.raises(StoreProvisionError):
        opening(login, evolved)


def test_dry_run_reports_the_missing_field_and_changes_nothing(tenant, card_schema):
    # Arrange
    scope, owner, migration, _login = tenant
    # Act
    result = migrate_store(
        migration,
        _evolved(card_schema),
        namespace=scope.namespace,
        owner_role=owner,
        dry_run=True,
    )
    # Assert
    assert (result.before.missing_fields, "summary" in _columns(scope.namespace)) == (
        ("summary",),
        False,
    )


def test_owner_migration_adds_the_declared_field(tenant, card_schema):
    # Arrange
    scope, owner, migration, _login = tenant
    # Act
    result = migrate_store(
        migration, _evolved(card_schema), namespace=scope.namespace, owner_role=owner
    )
    # Assert
    assert (result.applied, "summary" in _columns(scope.namespace)) == (True, True)


def test_migrated_column_stays_owned_by_the_owner_role(tenant, card_schema):
    # Arrange
    scope, owner, migration, _login = tenant
    migrate_store(
        migration, _evolved(card_schema), namespace=scope.namespace, owner_role=owner
    )
    # Act
    with psycopg.connect(BASE_DSN) as connection:
        found = connection.execute(
            "SELECT pg_get_userbyid(c.relowner) FROM pg_class c "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname=%s AND c.relname='cards_rows'",
            (scope.namespace,),
        ).fetchone()[0]
    # Assert
    assert found == owner


def test_second_migration_is_a_no_op(tenant, card_schema):
    # Arrange
    scope, owner, migration, _login = tenant
    evolved = _evolved(card_schema)
    migrate_store(migration, evolved, namespace=scope.namespace, owner_role=owner)
    # Act
    result = migrate_store(
        migration, evolved, namespace=scope.namespace, owner_role=owner
    )
    # Assert
    assert (result.before.current, result.applied) == (True, False)


def test_restricted_login_opens_and_writes_after_migration(tenant, card_schema):
    # Arrange
    scope, owner, migration, login = tenant
    evolved = _evolved(card_schema)
    migrate_store(migration, evolved, namespace=scope.namespace, owner_role=owner)
    # Act
    with open_tenant_store(
        login,
        evolved,
        scope,
        node="synthetic_web",
        writer_policy=WriterPolicy.MULTI_WRITER,
        owner_role=owner,
    ) as store:
        store.put(
            {"id": "c1", "status": "open", "summary": "after migration"},
            expected_revision=NEW_RECORD,
        )
        observed = store.get({"id": "c1"}).values["summary"]
    # Assert
    assert observed == "after migration"


def test_restricted_open_after_migration_sends_no_ddl(tenant, card_schema):
    # Arrange
    scope, owner, migration, login = tenant
    evolved = _evolved(card_schema)
    migrate_store(migration, evolved, namespace=scope.namespace, owner_role=owner)
    dialect = _RecordingDialect()
    # Act
    _open_restricted(login, evolved, dialect).close()
    ddl = [s for s in dialect.sent if s.lstrip().upper().startswith(_DDL_PREFIXES)]
    # Assert
    assert ddl == []


def test_migrate_stores_finds_every_tenant_namespace(tenant, card_schema):
    # Arrange
    scope, owner, migration, _login = tenant
    # Act
    results = migrate_stores(
        migration, [_evolved(card_schema)], all_namespaces=True, owner_role=owner
    )
    mine = [r for r in results if r.namespace == scope.namespace]
    # Assert
    assert [(r.applied, r.ok) for r in mine] == [(True, True)]


def test_migration_refuses_a_store_that_was_never_provisioned(pg_schemas, card_schema):
    # Arrange
    namespace = pg_schemas("migrate_absent")
    target = StoreTarget.postgres(BASE_DSN, pkg="migrate_test")
    # Act
    migrating = migrate_store
    # Assert
    with pytest.raises(StoreProvisionError, match="does not exist"):
        migrating(target, card_schema, namespace=namespace)


@pytest.fixture
def schema_module_dir(tmp_path):
    """``tmp_path`` importable for the duration of one test (no monkeypatch)."""
    sys.path.insert(0, str(tmp_path))
    try:
        yield tmp_path
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("evolved_schema_for_cli", None)


def test_cli_migrates_a_tenant_namespace(tenant, schema_module_dir):
    # Arrange
    scope, owner, _migration, _login = tenant
    module = schema_module_dir / "evolved_schema_for_cli.py"
    module.write_text(
        textwrap.dedent(
            """
            from scitex_dev.store import (
                FieldKind, FieldPolicy, FieldRole, MergeRule, Schema,
            )

            def _p(kind, role, required, merge, indexed):
                return FieldPolicy(kind=kind, role=role, required=required,
                                   merge=merge, indexed=indexed)

            EVOLVED = Schema.build("cards", {
                "id": _p(FieldKind.TEXT, FieldRole.IDENTITY, True,
                         MergeRule.IMMUTABLE, False),
                "status": _p(FieldKind.TEXT, FieldRole.DATA, False,
                             MergeRule.LAST_WRITER_WINS, True),
                "hidden": _p(FieldKind.BOOL, FieldRole.HIDE_FLAG, False,
                             MergeRule.LAST_WRITER_WINS, False),
                "summary": _p(FieldKind.TEXT, FieldRole.DATA, False,
                              MergeRule.LAST_WRITER_WINS, False),
            })
            """
        )
    )
    from scitex_dev._cli._root import main

    # Act
    outcome = CliRunner().invoke(
        main,
        [
            "store",
            "migrate",
            "--dsn",
            BASE_DSN,
            "--schema",
            "evolved_schema_for_cli:EVOLVED",
            "--namespace",
            scope.namespace,
            "--owner-role",
            owner,
        ],
    )
    # Assert
    assert (outcome.exit_code, "summary" in _columns(scope.namespace)) == (
        0,
        True,
    ), outcome.output


# ---------------------------------------------------------------------------
# a store that lacks only an index
# ---------------------------------------------------------------------------


def _with_an_index_on_id(schema: Schema) -> Schema:
    """``schema`` with one more index, on a column that already exists."""
    indexed = FieldPolicy(
        kind=FieldKind.TEXT,
        role=FieldRole.IDENTITY,
        required=True,
        merge=MergeRule.IMMUTABLE,
        indexed=True,
    )
    return Schema.build(schema.name, {**schema.fields, "id": indexed})


def test_a_role_that_may_not_add_an_index_can_still_use_the_store(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    # Act
    with _open_restricted(login, _with_an_index_on_id(card_schema)) as store:
        store.put({"id": "c1", "status": "kept"}, expected_revision=ANY_REVISION)
        found = store.get({"id": "c1"}).values["status"]
    # Assert
    assert found == "kept"


def test_opening_without_an_index_sends_no_ddl_and_names_it(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    dialect = _RecordingDialect()
    # Act
    with _open_restricted(login, _with_an_index_on_id(card_schema), dialect) as store:
        missing = store.missing_indexes
    ddl = [s for s in dialect.sent if s.lstrip().upper().startswith(_DDL_PREFIXES)]
    # Assert
    assert (missing, ddl) == (("cards_rows_id_idx",), [])


def test_a_missing_field_is_refused_also_when_an_index_is_missing(tenant, card_schema):
    # Arrange
    _scope, _owner, _migration, login = tenant
    both = _evolved(_with_an_index_on_id(card_schema))
    # Act
    opening = _open_restricted
    # Assert
    with pytest.raises(StoreSchemaOutdatedError):
        opening(login, both)


def test_after_the_owners_migration_nothing_is_missing(tenant, card_schema):
    # Arrange
    scope, owner, migration, login = tenant
    indexed = _with_an_index_on_id(card_schema)
    migrate_store(migration, indexed, namespace=scope.namespace, owner_role=owner)
    # Act
    with _open_restricted(login, indexed) as store:
        missing = store.missing_indexes
    # Assert
    assert missing == ()


def test_an_owner_still_gets_the_index_created(pg_schemas, card_schema):
    # Arrange
    target = StoreTarget.postgres(scoped_dsn(pg_schemas("owner")), pkg="cards")
    options = {"node": "node-owner", "writer_policy": WriterPolicy.MULTI_WRITER}
    Store(target, card_schema, **options).close()
    indexed = _with_an_index_on_id(card_schema)
    # Act
    with Store(target, indexed, **options) as store:
        names = store._first_column_values(store.dialect.indexes_sql("cards_rows"))
    # Assert
    assert "cards_rows_id_idx" in names


# ---------------------------------------------------------------------------
# the same on a managed database, where no opening ever creates anything
# ---------------------------------------------------------------------------


@pytest.fixture
def managed(card_schema):
    """A managed store: the targets of its administrator and of an application.

    On a server of its own, because the two roles that make a database managed
    hold for the whole server, and other tests run on the shared one.
    """
    with ephemeral_cluster_dsn() as admin_dsn:
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            admin.execute(f"CREATE ROLE {DEFAULT_OWNER_ROLE} NOLOGIN")
            admin.execute(f"CREATE ROLE {DEFAULT_WRITER_ROLE} NOLOGIN")
            admin.execute(f"CREATE ROLE app LOGIN IN ROLE {DEFAULT_WRITER_ROLE}")
            admin.execute(f"GRANT CREATE, USAGE ON SCHEMA public TO {DEFAULT_OWNER_ROLE}")
        administrator = StoreTarget.postgres(admin_dsn, pkg="cards")
        provision_store_acl(administrator, card_schema)
        application = StoreTarget.postgres(
            admin_dsn.replace("postgres@", "app@", 1), pkg="cards"
        )
        yield administrator, application


def test_an_application_uses_a_managed_store_that_lacks_an_index(managed, card_schema):
    # Arrange
    _administrator, application = managed
    # Act
    with _open_restricted(application, _with_an_index_on_id(card_schema)) as store:
        store.put({"id": "c1", "status": "kept"}, expected_revision=ANY_REVISION)
        found = (store.get({"id": "c1"}).values["status"], store.missing_indexes)
    # Assert
    assert found == ("kept", ("cards_rows_id_idx",))


def test_a_managed_store_gets_no_index_by_being_opened(managed, card_schema):
    # Arrange
    # The administrator could create it, but only a migration may.
    administrator, _application = managed
    dialect = _RecordingDialect()
    # Act
    with _open_restricted(
        administrator, _with_an_index_on_id(card_schema), dialect
    ) as store:
        missing = store.missing_indexes
    ddl = [s for s in dialect.sent if s.lstrip().upper().startswith(_DDL_PREFIXES)]
    # Assert
    assert (missing, ddl) == (("cards_rows_id_idx",), [])


def test_a_missing_field_is_still_refused_on_a_managed_database(managed, card_schema):
    # Arrange
    _administrator, application = managed
    # Act
    opening = _open_restricted
    # Assert
    with pytest.raises(StoreProvisionError):
        opening(application, _evolved(_with_an_index_on_id(card_schema)))


def test_the_migration_adds_the_index_to_a_managed_store(managed, card_schema):
    # Arrange
    administrator, application = managed
    indexed = _with_an_index_on_id(card_schema)
    # Act
    migrate_store(administrator, indexed, owner_role=DEFAULT_OWNER_ROLE)
    with _open_restricted(application, indexed) as store:
        missing = store.missing_indexes
    # Assert
    assert missing == ()


# EOF
