"""Org walk: skips, dist names, tag dates and per-repo failure isolation."""

from datetime import timedelta

from scitex_dev._ecosystem._pypi_publication import (
    load_config,
    run_audit,
    summarize_results,
)

from ._fixtures import NOW, FakeGitHub, FakePyPI, pyproject, repo


def _by_repo(results):
    return {r.repo: r for r in results}


def _org():
    return FakeGitHub(
        repos=[
            repo("scitex-python"),
            repo("scitex-plt"),
            repo("old-thing", archived=True),
            repo("hermes-agent", fork=True),
            repo("scitex-affairs-private-history"),
            repo("docs-only"),
            repo("no-tags"),
            repo("private-app"),
            repo("flaky"),
        ],
        tags={
            "scitex-python": ["v2.30.12", "v2.30.13"],
            "scitex-plt": ["v0.24.6", "v0.24.9"],
            "private-app": ["v0.1.0"],
        },
        files={
            ("scitex-python", "v2.30.13"): pyproject("scitex"),
            ("scitex-plt", "v0.24.9"): pyproject("scitex-plt"),
            ("no-tags", "main"): pyproject("no-tags"),
            ("private-app", "v0.1.0"): pyproject("private-app"),
        },
        dates={
            ("scitex-python", "v2.30.13"): NOW - timedelta(days=3),
            ("scitex-plt", "v0.24.9"): NOW - timedelta(days=110),
            ("private-app", "v0.1.0"): NOW - timedelta(days=9),
        },
        boom=["flaky"],
    )


def _pypi():
    return FakePyPI({"scitex": ["2.30.12", "2.30.13"], "scitex-plt": ["0.24.6"]})


def test_every_class_is_reached_from_one_org_walk():
    # Arrange
    pypi = _pypi()
    # Act
    results = _by_repo(run_audit(load_config(), _org(), pypi, now=NOW))
    # Assert
    assert {name: r.klass for name, r in results.items()} == {
        "scitex-python": "ok",
        "scitex-plt": "tagged-not-published",
        "old-thing": "skipped",
        "hermes-agent": "skipped",
        "scitex-affairs-private-history": "skipped",
        "docs-only": "no-pyproject",
        "no-tags": "no-tag",
        "private-app": "no-pypi",
        "flaky": "error",
    }


def test_dist_name_comes_from_pyproject_not_the_repo_name():
    # Arrange -- repo scitex-python publishes the dist `scitex`
    pypi = _pypi()
    # Act
    run_audit(load_config(), _org(), pypi, now=NOW)
    # Assert
    assert ("scitex" in pypi.asked, "scitex-python" in pypi.asked) == (True, False)


def test_a_failing_repo_is_an_error_row_naming_the_cause():
    # Arrange
    pypi = _pypi()
    # Act
    results = _by_repo(run_audit(load_config(), _org(), pypi, now=NOW))
    # Assert
    assert "HTTP 502" in results["flaky"].detail


def test_only_filter_limits_the_walk():
    # Arrange
    pypi = _pypi()
    # Act
    results = run_audit(load_config(), _org(), pypi, now=NOW, only=("scitex-plt",))
    # Assert
    assert [r.repo for r in results] == ["scitex-plt"]


def test_summary_counts_every_class_including_zero():
    # Arrange
    results = run_audit(load_config(), _org(), _pypi(), now=NOW)
    # Act
    counts = summarize_results(results)
    # Assert
    assert (
        counts["tagged-not-published"],
        counts["tagged-pending"],
        sum(counts.values()),
    ) == (1, 0, 9)
