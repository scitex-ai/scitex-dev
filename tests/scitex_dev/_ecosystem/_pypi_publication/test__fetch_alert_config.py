"""PEP 691 fetch (injected opener), pyproject parsing, alert batching, config."""

import io
import json
import os
import urllib.error
from datetime import timedelta

import pytest

from scitex_dev._ecosystem._pypi_publication import (
    build_dedupe_key,
    compose_alert,
    fetch_pypi_versions,
    load_config,
)
from scitex_dev._ecosystem._pypi_publication._config import merge_config
from scitex_dev._ecosystem._pypi_publication._fetch import PEP691_ACCEPT, read_dist_name
from scitex_dev._ecosystem._pypi_publication._model import classify_release

from ._fixtures import NOW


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


def _finding(repo, tag, days):
    return classify_release(
        repo=repo,
        dist=repo,
        tag=tag,
        tag_date=NOW - timedelta(days=days),
        pypi_versions=["0.0.1"],
        now=NOW,
        threshold_hours=24,
    )


def _two_findings():
    return [_finding("scitex-db", "v0.2.3", 60), _finding("scitex-plt", "v0.24.9", 110)]


def test_alert_batches_every_finding_into_one_notice():
    # Arrange
    findings = _two_findings()
    # Act
    data = compose_alert(findings, "scitex-ai", host="h")
    # Assert
    assert (data["kind"], data["title"], len(data["done"])) == (
        "FYI",
        "2 scitex-ai release(s) tagged but not on PyPI",
        2,
    )


def test_alert_lists_the_oldest_finding_first():
    # Arrange
    findings = _two_findings()
    # Act
    data = compose_alert(findings, "scitex-ai", host="h")
    # Assert
    assert data["done"][0].startswith("scitex-plt v0.24.9")


def test_dedupe_key_ignores_order_and_age():
    # Arrange
    reordered = [
        _finding("scitex-plt", "v0.24.9", 111),
        _finding("scitex-db", "v0.2.3", 61),
    ]
    # Act
    same = build_dedupe_key(_two_findings()) == build_dedupe_key(reordered)
    # Assert
    assert same


def test_dedupe_key_changes_with_the_finding_set():
    # Arrange
    findings = _two_findings()
    # Act
    differs = build_dedupe_key(findings) != build_dedupe_key(findings[:1])
    # Assert
    assert differs


def test_default_config_carries_the_exceptions_not_code():
    # Arrange
    expected = (True, 24.0, "ops", "org-ci")
    # Act
    cfg = load_config()
    # Assert
    assert (
        "hermes-agent" in cfg.skip_repos,
        cfg.threshold_hours,
        cfg.notify.profile,
        cfg.card.scope,
    ) == expected


def test_host_override_merges_over_the_default(tmp_path):
    # Arrange
    override = tmp_path / "o.yaml"
    override.write_text("threshold_hours: 48\nskip_repos:\n  extra: why\n")
    # Act
    cfg = load_config(override)
    # Assert
    assert (cfg.threshold_hours, {"hermes-agent", "extra"} <= set(cfg.skip_repos)) == (
        48.0,
        True,
    )


def test_explicit_missing_config_is_an_error(tmp_path):
    # Arrange
    missing = tmp_path / "missing.yaml"
    # Act
    call = lambda: load_config(missing)
    # Assert
    with pytest.raises(FileNotFoundError):
        call()


def test_merge_replaces_scalars_and_merges_mappings():
    # Arrange
    base, override = {"a": 1, "m": {"x": 1, "y": 2}}, {"a": 2, "m": {"y": 3}}
    # Act
    merged = merge_config(base, override)
    # Assert
    assert merged == {"a": 2, "m": {"x": 1, "y": 3}}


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
