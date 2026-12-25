"""``scitex-dev store migrate`` against a real, throwaway PostgreSQL."""

from __future__ import annotations

import json
import os
import sys
import textwrap
from uuid import uuid4

import pytest

psycopg = pytest.importorskip("psycopg")

from click.testing import CliRunner
from scitex_dev._cli._root import main
from scitex_dev.store import Store, StoreTarget, WriterPolicy
from scitex_dev.store.testing import ephemeral_schema, writable_dsn

LOCK_LIMIT = "SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S"

DECLARATIONS = """
from scitex_dev.store import FieldKind, FieldPolicy, FieldRole, MergeRule, Schema

ID = FieldPolicy(kind=FieldKind.TEXT, role=FieldRole.IDENTITY, required=True,
                 merge=MergeRule.IMMUTABLE, indexed=False)
NOTE = FieldPolicy(kind=FieldKind.TEXT, role=FieldRole.DATA, required=False,
                   merge=MergeRule.LAST_WRITER_WINS, indexed=False)

DEPLOYED = Schema.build("cards", {"id": ID})
EVOLVED = Schema.build("cards", {"id": ID, "note": NOTE})
UNUSED = Schema.build("unused", {"id": ID})
"""


@pytest.fixture(scope="module")
def server():
    with writable_dsn() as dsn:
        yield dsn


@pytest.fixture
def declarations(tmp_path):
    """The name of an importable module that declares the stores."""
    name = f"declared_{uuid4().hex[:8]}"
    (tmp_path / f"{name}.py").write_text(textwrap.dedent(DECLARATIONS))
    sys.path.insert(0, str(tmp_path))
    try:
        yield name
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop(name, None)


@pytest.fixture
def deployed(server, declarations):
    """The address of a namespace that holds the ``cards`` store only."""
    schema = __import__(declarations).DEPLOYED
    with ephemeral_schema(server, prefix="cli_store") as dsn:
        target = StoreTarget.postgres(dsn, pkg="cards")
        Store(target, schema, node="n", writer_policy=WriterPolicy.MULTI_WRITER).close()
        yield dsn


@pytest.fixture
def lock_limit():
    """Set the lock limit, or none; what was there comes back afterwards."""
    saved = os.environ.pop(LOCK_LIMIT, None)

    def set_it(seconds: str) -> None:
        os.environ[LOCK_LIMIT] = seconds

    try:
        yield set_it
    finally:
        os.environ.pop(LOCK_LIMIT, None)
        if saved is not None:
            os.environ[LOCK_LIMIT] = saved


def _migrate(dsn: str, module: str, *names: str, options: tuple[str, ...] = ()):
    chosen = [part for name in names for part in ("--schema", f"{module}:{name}")]
    return CliRunner().invoke(
        main, ["store", "migrate", "--dsn", dsn, *chosen, *options]
    )


def _migrate_while_read(dsn: str, module: str) -> str:
    """The output of a migration while another session reads the table."""
    with psycopg.connect(dsn) as reader:
        reader.execute("SELECT count(*) FROM cards_rows")
        return _migrate(dsn, module, "EVOLVED").output


def test_a_blocked_migration_gives_up_after_two_seconds(
    deployed, declarations, lock_limit
):
    # Arrange
    # Act
    said = _migrate_while_read(deployed, declarations)
    # Assert
    assert "waited more than 2000 ms" in said


def test_a_blocked_migration_obeys_the_variable(deployed, declarations, lock_limit):
    # Arrange
    lock_limit("0.3")
    # Act
    said = _migrate_while_read(deployed, declarations)
    # Assert
    assert "waited more than 300 ms" in said


def test_a_store_without_tables_does_not_fail_the_others(deployed, declarations):
    # Arrange
    # Act
    outcome = _migrate(deployed, declarations, "UNUSED", "EVOLVED")
    # Assert
    assert outcome.exit_code == 0, outcome.output


def test_a_store_without_tables_is_named(deployed, declarations):
    # Arrange
    # Act
    said = _migrate(deployed, declarations, "UNUSED", "EVOLVED").output
    # Assert
    assert ("absent   unused in " in said, "added" in said) == (True, True)


def test_the_json_marks_the_store_without_tables(deployed, declarations):
    # Arrange
    # Act
    outcome = _migrate(
        deployed, declarations, "UNUSED", "DEPLOYED", options=("--json",)
    )
    marks = [(row["schema"], row["absent"]) for row in json.loads(outcome.stdout)]
    # Assert
    assert marks == [("unused", True), ("cards", False)]


def test_it_fails_when_no_store_is_there_at_all(deployed, declarations):
    # Arrange
    # Act
    outcome = _migrate(deployed, declarations, "UNUSED")
    # Assert
    assert (outcome.exit_code, "no stores found" in outcome.output) == (1, True)


def test_a_failed_store_still_fails_the_command(deployed, declarations):
    # Arrange
    with psycopg.connect(deployed) as admin:
        admin.execute("DROP TABLE cards_oplog")
    # Act
    outcome = _migrate(deployed, declarations, "UNUSED", "EVOLVED")
    # Assert
    assert (outcome.exit_code, "FAILED   cards" in outcome.output) == (1, True)


def test_a_store_that_is_in_no_namespace_is_named(deployed, declarations):
    # Arrange
    # Act
    outcome = _migrate(deployed, declarations, "UNUSED", options=("--all-namespaces",))
    # Assert
    assert "absent   unused: it has no tables anywhere" in outcome.output


# EOF
