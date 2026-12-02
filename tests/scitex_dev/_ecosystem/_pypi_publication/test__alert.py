"""One batched ops notice per run; dedupe on the set of findings."""

from datetime import timedelta

from scitex_dev._ecosystem._pypi_publication._alert import build_dedupe_key, compose_alert
from scitex_dev._ecosystem._pypi_publication._model import classify_release

from ._fixtures import NOW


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


