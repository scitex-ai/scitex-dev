"""No answer from the package index is not "up to date"."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from scitex_dev._release.versions import _determine_status, ask_pypi


class _Index(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.strip("/").split("/")[0]
        code = {"demo": 200, "never-published": 404}.get(name, 503)
        body = json.dumps({"info": {"version": "1.2.3"}}).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep the test output quiet."""


@pytest.fixture
def index():
    """A small package index on this machine."""
    server = HTTPServer(("127.0.0.1", 0), _Index)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize(
    "package,expected",
    [
        ("demo", ("1.2.3", "")),
        ("never-published", (None, "")),
        ("broken", (None, "HTTP 503")),
    ],
)
def test_no_such_package_is_an_answer_and_a_failure_is_not(index, package, expected):
    # Arrange
    # Act
    answer = ask_pypi(package, index=index)
    # Assert
    assert answer == expected


def test_an_index_that_does_not_answer_is_a_problem():
    # Arrange
    nobody_listens = "http://127.0.0.1:1"
    # Act
    version, problem = ask_pypi("demo", index=nobody_listens)
    # Assert
    assert problem != ""


@pytest.mark.parametrize("remote,expected", [({"error": "x"}, "unknown"), ({}, "ok")])
def test_status_is_unknown_when_pypi_was_not_compared(remote, expected):
    # Arrange
    info = {
        "local": {"pyproject_toml": "1.0.0", "installed": "1.0.0"},
        "remote": {"pypi": None, **remote},
    }
    # Act
    status, _ = _determine_status(info)
    # Assert
    assert status == expected
