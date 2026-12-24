"""The newest releases, asked from a real small web server."""

from __future__ import annotations

import functools
import http.server
import json
import threading

import pytest
from scitex_dev._skills_drift import _releases


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@pytest.fixture
def index(tmp_path):
    for name, urls in {
        "tiny": [{"upload_time_iso_8601": "2026-12-24T11:39:20.102397Z"}],
        "withdrawn": [],
    }.items():
        (tmp_path / name).mkdir()
        page = {"info": {"version": "1.2.0"}, "urls": urls}
        (tmp_path / name / "json").write_text(json.dumps(page))
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken/json").write_text("<html>")
    handler = functools.partial(_Quiet, directory=str(tmp_path))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


@pytest.fixture
def answer(index):
    names = ["tiny", "withdrawn", "unknown", "broken"]
    return _releases.newest_releases({n: n for n in names}, index)


def test_a_release_carries_its_version(answer):
    # Arrange
    releases = answer[0]
    # Act
    versions = [(r.package, r.version) for r in releases]
    # Assert
    assert versions == [("tiny", "1.2.0")]


def test_a_package_without_files_or_page_is_absent(answer):
    # Arrange
    expected = ["withdrawn", "unknown"]
    # Act
    absent = answer[1]
    # Assert
    assert absent == expected


def test_an_unreadable_answer_is_an_error_and_not_absence(answer):
    # Arrange
    expected = ["broken"]
    # Act
    errors = list(answer[2])
    # Assert
    assert errors == expected


def test_a_requirement_has_the_extras_of_the_release_tester(answer):
    # Arrange
    uploaded = answer[0][0].uploaded
    release = _releases.Release("scitex-io", "scitex_io", "1.0", uploaded)
    # Act
    requirement = release.requirement
    # Assert
    assert requirement == "scitex-io[scientific,mcp]==1.0"


def test_archived_packages_are_left_out():
    # Arrange
    archived = "scitex-bridge"
    # Act
    packages = _releases.ecosystem_packages()
    # Assert
    assert archived not in packages
