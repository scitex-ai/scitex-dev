"""Which DSN a test may use. Decided without a connection."""

from __future__ import annotations

import pytest

pytest.importorskip("psycopg")

from scitex_dev.store._testing_target import refusal_reason


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://ci:ci@127.0.0.1:49153/ci",
        "postgresql://ci@localhost/ci",
        "postgresql://ci@[::1]:5432/ci",
        "postgresql://postgres@/postgres?host=/tmp/run&port=5432",
        "postgresql://postgres@%2Ftmp%2Frun/postgres",
        "host=127.0.0.1 port=5432 dbname=ci",
        "host=127.0.0.1,localhost port=5432, dbname=ci",
    ],
)
def test_a_disposable_server_on_this_machine_is_accepted(dsn):
    # Arrange
    environ = {}
    # Act
    reason = refusal_reason(dsn, environ)
    # Assert
    assert reason is None


@pytest.mark.parametrize(
    ("dsn", "environ", "expected"),
    [
        ("postgresql://u@db.example.org:5432/s", {}, "not on this machine"),
        ("postgresql://u@127.0.0.1,db.example.org/s", {}, "not on this machine"),
        ("host=localhost hostaddr=192.0.2.7", {}, "not on this machine"),
        ("postgresql://u@127.0.0.1:55432/s", {}, "managed store"),
        ("postgresql://u@127.0.0.1:55433/s", {}, "managed store"),
        ("postgresql://u@127.0.0.1:055432/s", {}, "managed store"),
        ("postgresql://u@127.0.0.1:%2055433/s", {}, "managed store"),
        ("host=localhost port=+55432", {}, "managed store"),
        ("postgresql://u@localhost/s", {"PGPORT": "055432"}, "managed store"),
        ("postgresql://u@/s?host=/home/u/run&port=55432", {}, "managed store"),
        ("postgresql://u@localhost/s", {"PGPORT": "55432"}, "managed store"),
        ("postgresql:///s", {}, "does not name its host"),
        ("service=store host=localhost", {}, "names a service"),
        ("postgresql://u@localhost/s", {"PGHOSTADDR": "192.0.2.7"}, "PGHOSTADDR"),
        ("postgresql://u@localhost/s", {"PGSERVICE": "store"}, "PGSERVICE"),
        ("no connection string", {}, "not a valid"),
    ],
)
def test_any_other_server_is_refused_with_its_reason(dsn, environ, expected):
    # Arrange
    # Act
    reason = refusal_reason(dsn, environ)
    # Assert
    assert expected in (reason or "")


def test_the_reason_does_not_repeat_the_password():
    # Arrange
    dsn = "postgresql://u:open-sesame@db.example.org/s"
    # Act
    reason = refusal_reason(dsn, {})
    # Assert
    assert "open-sesame" not in reason


# EOF
