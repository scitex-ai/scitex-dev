"""No message about a database address repeats its password."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("psycopg")

from click.testing import CliRunner
from scitex_dev._cli._root import main
from scitex_dev.store import StoreError, StoreTarget, host_store
from scitex_dev.store._dialect._postgres import PostgresDialect
from scitex_dev.store._locator import PostgresDsn
from scitex_dev.store._mask import HIDDEN, driver_message, mask_address
from scitex_dev.store._target import Backend
from scitex_dev.store._testing_target import refusal_reason

#: Every address below holds this word in its password, and nowhere else.
SECRET = "sesame"

#: Addresses that do not start as a store address must.
WRONG_START = [
    "postgresql+psycopg://bob:sesame@db.example.org:5432/s",
    "postgressql://bob:sesame@db.example.org/s",
    "postgres:/bob:sesame@db.example.org/s",
    "//bob:sesame@db.example.org/s",
    "bob:sesame@db.example.org:5432/s",
    " postgresql://bob:sesame@db.example.org/s",
    "'postgresql://bob:sesame@db.example.org/s'",
    "mysql://bob:open@sesame@db.example.org/s",
    "mysql://bob:open/sesame@db.example.org/s",
    "mysql://bob:open?sesame@db.example.org/s",
    "mysql://bob:open#sesame@db.example.org/s",
    "mysql://bob:12/sesame@db.example.org/s",
    "mysql://bob:open sesame@db.example.org/s",
    "host=db.example.org user=bob password=sesame dbname=s",
    "host=db.example.org password = sesame",
    "password=open@sesame host=db.example.org",
    "password='open sesame' host=db.example.org",
    "password=open/sesame",
    "bob:sesame",
    "sesame",
]

#: Addresses with the right start and a password that was not encoded.
DAMAGED = [
    "postgresql://bob:open@sesame@127.0.0.1:1/s",
    "postgresql://bob:open/sesame@127.0.0.1:1/s",
    "postgresql://bob:12/sesame@127.0.0.1:1/s",
    "postgresql://bob:open?sesame@127.0.0.1:1/s",
    "postgresql://bob:[sesame@127.0.0.1:1/s",
    "postgresql://bob:sesame%zz@127.0.0.1:1/s",
    "postgresql://127.0.0.1:1/s?user=bob&password=sesame%zz",
]


@pytest.fixture
def store_dsn_variable():
    """Set the real variable for one test and put back what was there."""
    saved = os.environ.get("SCITEX_STORE_DSN")

    def set_it(value: str) -> None:
        os.environ["SCITEX_STORE_DSN"] = value

    try:
        yield set_it
    finally:
        os.environ.pop("SCITEX_STORE_DSN", None)
        if saved is not None:
            os.environ["SCITEX_STORE_DSN"] = saved


def _message(action) -> str:
    """What ``action`` says when it refuses."""
    try:
        action()
    except (StoreError, ValueError) as exc:
        return str(exc)
    raise AssertionError("the address was accepted")


@pytest.mark.parametrize("address", WRONG_START + DAMAGED)
def test_the_mask_never_shows_the_password(address):
    # Arrange
    # Act
    shown = mask_address(address)
    # Assert
    assert SECRET not in shown


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (
            "postgresql://bob:sesame@db.example.org:5432/s",
            "postgres[host=db.example.org db=s port=5432]",
        ),
        (
            "postgresql://bob@/s?host=/run/pg&port=5432",
            "postgres[host=/run/pg db=s port=5432]",
        ),
        ("postgresql://bob@[::1]:5432/s", "postgres[host=::1 db=s port=5432]"),
        ("postgresql://bob@a:1,b:2/s", "postgres[host=a,b db=s port=1,2]"),
        ("mysql://bob:sesame@db/s", "mysql[host=db db=s]"),
        ("host=db user=bob password=sesame", "key=value[host=db db=?]"),
        ("/var/lib/cards.db", "/var/lib/cards.db"),
        ("bob:sesame@db/s", HIDDEN),
    ],
)
def test_the_mask_shows_what_is_known_to_be_harmless(address, expected):
    # Arrange
    # Act
    shown = mask_address(address)
    # Assert
    assert shown == expected


@pytest.mark.parametrize("address", WRONG_START)
def test_the_store_variable_is_refused_without_its_password(
    address, store_dsn_variable
):
    # Arrange
    store_dsn_variable(address)
    # Act
    message = _message(lambda: host_store(pkg="cards"))
    # Assert
    assert SECRET not in message


@pytest.mark.parametrize("address", WRONG_START)
def test_a_locator_is_refused_without_its_password(address):
    # Arrange
    # Act
    message = _message(lambda: PostgresDsn(address))
    # Assert
    assert SECRET not in message


def test_a_text_as_locator_is_refused_without_its_password():
    # Arrange
    address = "postgresql://bob:sesame@db.example.org/s"
    # Act
    message = _message(lambda: StoreTarget(Backend.POSTGRES, address, "cards", "s"))
    # Assert
    assert SECRET not in message


def test_the_repr_of_a_target_does_not_show_the_password():
    # Arrange
    target = StoreTarget.postgres("postgresql://bob:sesame@db/s", pkg="cards")
    # Act
    shown = repr(target)
    # Assert
    assert SECRET not in shown


@pytest.mark.parametrize("address", DAMAGED)
def test_a_failed_connection_does_not_show_the_password(address):
    # Arrange
    target = StoreTarget.postgres(address, pkg="cards")
    # Act
    message = _message(lambda: PostgresDialect().connect(target, timeout=2))
    # Assert
    assert SECRET not in message


def test_a_failed_connection_to_a_sound_address_still_says_why():
    # Arrange
    target = StoreTarget.postgres("postgresql://bob:sesame@127.0.0.1:1/s", pkg="cards")
    # Act
    message = _message(lambda: PostgresDialect().connect(target, timeout=2))
    # Assert
    assert "refused" in message


def test_a_password_in_the_text_of_the_driver_is_replaced():
    # Arrange
    error = RuntimeError("bad token: open%20sesame, open sesame")
    # Act
    message = driver_message(error, "postgresql://bob:open%20sesame@db/s")
    # Assert
    assert message == "bad token: ***, ***"


def test_the_reason_against_a_test_server_does_not_show_the_password():
    # Arrange
    address = "postgresql://bob:open@sesame@127.0.0.1:5432/s"
    # Act
    reason = refusal_reason(address, {})
    # Assert
    assert SECRET not in reason


@pytest.mark.parametrize("address", WRONG_START)
def test_the_migrate_command_refuses_an_address_without_its_password(address):
    # Arrange
    command = ["store", "migrate", "--schema", "no.such:thing", "--dsn", address]
    # Act
    outcome = CliRunner().invoke(main, command)
    # Assert
    assert ("--dsn" in outcome.output, SECRET in outcome.output) == (True, False)


# EOF
