"""No test connects to the server that ``SCITEX_STORE_DSN`` names.

Counted, not inferred: the variable points at a real listening socket, a real
child process does the work, and the listener counts who connects. The child
is needed because the variable must be there before the import, as it is in a
shell of a deployment's host.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

pytest.importorskip("psycopg")

from scitex_dev.store.testing import (
    ephemeral_cluster_dsn,
    ephemeral_schema,
    writable_dsn,
)

ROOT = Path(__file__).resolve().parents[3]

OPEN_ONE = """
from scitex_dev.store.testing import writable_dsn
with writable_dsn() as dsn:
    print(dsn)
"""


class _Listener:
    """A TCP server that counts connections and closes each at once."""

    def __init__(self) -> None:
        self._server = socket.create_server(("127.0.0.1", 0))
        self.connections = 0
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()

    @property
    def dsn(self) -> str:
        port = self._server.getsockname()[1]
        return f"postgresql://owner:open-sesame@127.0.0.1:{port}/scitex"

    def _accept(self) -> None:
        while True:
            try:
                connection, _ = self._server.accept()
            except OSError:
                return
            with connection:
                try:
                    greeting = connection.recv(1)
                except OSError:
                    greeting = b"reset"
            if greeting == b"!":  # our own close(), not a client
                return
            self.connections += 1

    def close(self) -> None:
        # Accepted in order: everything that connected earlier is counted first.
        with socket.create_connection(self._server.getsockname()) as last:
            last.sendall(b"!")
            self._thread.join(timeout=10)
        self._server.close()


def _run(argv: list[str], **overrides: str) -> tuple[subprocess.CompletedProcess, int]:
    """Run ``argv`` with a listener as the store; return it and the count."""
    listener = _Listener()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("SCITEX_STORE_DSN", "SCITEX_TEST_PG_DSN")
    }
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "src"), *filter(None, [env.get("PYTHONPATH")])]
    )
    env.update({name: listener.dsn for name in overrides.pop("point", "").split()})
    env.update(overrides)
    try:
        result = subprocess.run(
            argv, env=env, cwd=ROOT, capture_output=True, text=True, timeout=600
        )
    finally:
        listener.close()
    return result, listener.connections


@pytest.fixture(scope="module")
def with_a_store_configured():
    """``writable_dsn()`` in a process that has only the managed variable."""
    return _run([sys.executable, "-c", OPEN_ONE], point="SCITEX_STORE_DSN")


def test_the_configured_store_gets_no_connection(with_a_store_configured):
    # Arrange
    _, connections = with_a_store_configured
    # Act
    # Assert
    assert connections == 0


def test_a_throwaway_cluster_is_used_instead(with_a_store_configured):
    # Arrange
    result, _ = with_a_store_configured
    # Act
    offered = result.stdout
    # Assert
    assert "scitex-store-test-" in offered, result.stderr


def test_the_message_names_the_variable_to_set(with_a_store_configured):
    # Arrange
    result, _ = with_a_store_configured
    # Act
    said = result.stdout + result.stderr
    # Assert
    assert "set SCITEX_TEST_PG_DSN" in said


def test_the_message_does_not_show_the_password(with_a_store_configured):
    # Arrange
    result, _ = with_a_store_configured
    # Act
    said = result.stdout + result.stderr
    # Assert
    assert "open-sesame" not in said


def test_the_listener_counts_a_real_connection():
    # Arrange: the control. The same address, declared as a test server, is
    # connected to; without this, a count of 0 could mean a deaf listener.
    argv = [sys.executable, "-c", OPEN_ONE]
    # Act
    _, connections = _run(argv, point="SCITEX_TEST_PG_DSN")
    # Assert
    assert connections >= 1


def test_running_a_store_test_does_not_connect_to_the_configured_store():
    # Arrange: the conftest opens its cluster at import, in this suite and in
    # its child; the selected test builds real stores.
    argv = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        f"--rootdir={ROOT}",
        str(ROOT / "tests/scitex_dev/store/test__store_atomic.py"),
    ]  # fmt: skip
    # Act
    result, connections = _run(
        argv, point="SCITEX_STORE_DSN", SCITEX_DEV_ALLOW_PARTIAL_RUN="1"
    )
    # Assert
    assert (result.returncode, connections) == (0, 0), result.stdout[-3000:]


@pytest.fixture
def declared():
    """Set ``SCITEX_TEST_PG_DSN`` for one test."""
    saved = os.environ.get("SCITEX_TEST_PG_DSN")

    def _declare(value: str) -> None:
        os.environ["SCITEX_TEST_PG_DSN"] = value

    try:
        yield _declare
    finally:
        if saved is None:
            os.environ.pop("SCITEX_TEST_PG_DSN", None)
        else:
            os.environ["SCITEX_TEST_PG_DSN"] = saved


def test_a_declared_test_server_is_used_as_given(declared):
    # Arrange
    with ephemeral_cluster_dsn() as cluster:
        declared(cluster)
        # Act
        with writable_dsn() as offered:
            pass
    # Assert
    assert offered == cluster


def test_a_declared_server_elsewhere_is_an_error_not_a_fallback(declared):
    # Arrange
    declared("postgresql://u@db.example.org/s")
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="not on this machine"):
        with writable_dsn():
            pass


def test_no_schema_is_created_on_the_managed_store():
    # Arrange
    managed = "postgresql://u@127.0.0.1:55432/scitex"
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="managed store"):
        with ephemeral_schema(managed):
            pass


def test_an_ambient_port_does_not_choose_the_throwaway_socket():
    # Arrange
    argv = [sys.executable, "-c", OPEN_ONE]
    # Act
    result, _ = _run(argv, PGPORT="55432")
    # Assert
    assert result.returncode == 0, result.stderr


def test_without_an_ambient_port_the_address_names_only_the_host():
    """The release helpers of scitex-io and scitex-scholar accept nothing else."""
    # Arrange
    script = (
        "import os\n"
        "os.environ.pop('PGPORT', None)\n"
        "from urllib.parse import parse_qs, urlsplit\n"
        "from scitex_dev.store.testing import ephemeral_cluster_dsn\n"
        "with ephemeral_cluster_dsn() as dsn:\n"
        "    print('options:', sorted(parse_qs(urlsplit(dsn).query)))\n"
    )
    # Act
    result, _ = _run([sys.executable, "-c", script])
    # Assert
    assert "options: ['host']" in result.stdout, result.stderr


# EOF
