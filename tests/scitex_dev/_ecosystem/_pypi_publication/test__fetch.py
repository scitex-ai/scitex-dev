"""PEP 691 fetch through an injected opener, and pyproject dist names."""

import io
import json
import os
import urllib.error

import pytest

from scitex_dev._ecosystem._pypi_publication._fetch import (
    PEP691_ACCEPT,
    fetch_pypi_versions,
    read_dist_name,
)


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _opener(payload=None, status=200, seen=None):
    def opener(request, timeout):
        if seen is not None:
            seen.append(request)
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "x", {}, None)
        return _Response(json.dumps(payload).encode())

    return opener


PAYLOAD = {"meta": {"api-version": "1.4"}, "versions": ["0.1.0", "0.2.0"], "files": []}


def test_pypi_fetch_returns_the_index_versions():
    # Arrange
    opener = _opener(PAYLOAD)
    # Act
    versions = fetch_pypi_versions("scitex-plt", opener=opener)
    # Assert
    assert versions == ["0.1.0", "0.2.0"]


def test_pypi_fetch_asks_the_pep691_simple_index():
    # Arrange
    seen = []
    # Act
    fetch_pypi_versions("scitex-plt", opener=_opener(PAYLOAD, seen=seen))
    # Assert
    assert (seen[0].full_url, seen[0].get_header("Accept")) == (
        "https://pypi.org/simple/scitex-plt/",
        PEP691_ACCEPT,
    )


def test_pypi_404_means_no_project():
    # Arrange
    opener = _opener(status=404)
    # Act
    versions = fetch_pypi_versions("nope", opener=opener)
    # Assert
    assert versions is None


def test_pypi_outage_raises_rather_than_reading_as_unpublished():
    # Arrange
    opener = _opener(status=503)
    # Act
    call = lambda: fetch_pypi_versions("scitex", opener=opener)
    # Assert
    with pytest.raises(urllib.error.HTTPError):
        call()


@pytest.mark.parametrize(
    ("text", "expected"),
    [('[project]\nname = "scitex"\n', "scitex"), ("[tool.x]\na = 1\n", None)],
    ids=["named", "unnamed"],
)
def test_dist_name_is_project_name(text, expected):
    # Arrange
    source = text
    # Act
    name = read_dist_name(source)
    # Assert
    assert name == expected


@pytest.mark.skipif(
    os.environ.get("SCITEX_DEV_LIVE_PYPI") != "1",
    reason="live PyPI probe; opt in with SCITEX_DEV_LIVE_PYPI=1",
)
def test_live_pep691_index_answers_for_a_known_project():
    # Arrange
    dist = "scitex-dev"
    # Act
    versions = fetch_pypi_versions(dist)
    # Assert
    assert "0.68.2" in versions
