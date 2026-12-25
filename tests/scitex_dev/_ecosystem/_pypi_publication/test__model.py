"""The pure rule: which tag is latest, and when is it 'tagged but not on PyPI'."""

from datetime import timedelta

import pytest

from scitex_dev._ecosystem._pypi_publication._model import (
    NO_PYPI,
    OK,
    PENDING,
    UNPUBLISHED,
    RepoResult,
    classify_release,
    classify_untagged,
    select_latest_tag,
)

from ._fixtures import NOW


def _classify(tag="v0.24.9", age_h=48, versions=("0.24.6",), threshold=24):
    return classify_release(
        repo="scitex-plt",
        dist="scitex-plt",
        tag=tag,
        tag_date=NOW - timedelta(hours=age_h),
        pypi_versions=None if versions is None else list(versions),
        now=NOW,
        threshold_hours=threshold,
    )


@pytest.mark.parametrize(
    ("tags", "ignore", "expected"),
    [
        (["v0.9.0", "v0.10.0", "v0.10.0rc1"], (), "v0.10.0"),
        (["v0.22.0a7", "v0.21.3"], (), "v0.22.0a7"),
        (["v2026.bad.tag-x", "v1.0.0", "v9.9.9"], ("v9.9.9",), "v1.0.0"),
        (["release-1", "vfoo"], (), None),
    ],
    ids=[
        "pep440-not-lexicographic",
        "prerelease-when-highest",
        "skips-bad-and-ignored",
        "none-parse",
    ],
)
def test_latest_tag_is_the_pep440_highest_v_tag(tags, ignore, expected):
    # Arrange
    candidates = list(tags)
    # Act
    latest = select_latest_tag(candidates, ignore=ignore)
    # Assert
    assert latest == expected


def test_tag_older_than_threshold_and_absent_is_an_alert():
    # Arrange
    age_h = 48
    # Act
    result = _classify(age_h=age_h)
    # Assert
    assert (result.klass, result.is_alert, result.pypi_latest) == (
        UNPUBLISHED,
        True,
        "0.24.6",
    )


def test_young_missing_tag_is_pending_not_an_alert():
    # Arrange
    age_h = 3
    # Act
    result = _classify(age_h=age_h)
    # Assert
    assert (result.klass, result.is_alert) == (PENDING, False)


def test_published_tag_is_ok_with_pep440_equivalence():
    # Arrange -- the tag v1.0 and the upload 1.0.0 are the same release
    versions = ("0.9.0", "1.0.0")
    # Act
    result = _classify(tag="v1.0", versions=versions)
    # Assert
    assert result.klass == OK


def test_missing_pypi_project_is_info_never_alert():
    # Arrange
    versions = None
    # Act
    result = _classify(versions=versions, age_h=500)
    # Assert
    assert (result.klass, result.is_alert) == (NO_PYPI, False)


@pytest.mark.parametrize(
    "version, hours, klass",
    [
        ("1.1.0", 5, "version-not-tagged"),
        ("1.1.0", 0.5, "ok"),
        ("1.0.0", 5, "ok"),
        ("0.9.0", 5, "ok"),
        ("not a version", 5, "ok"),
    ],
)
def test_a_version_that_waits_without_a_tag_is_a_finding(version, hours, klass):
    # Arrange
    published = RepoResult(repo="a", klass="ok", dist="a", tag="v1.0.0", pypi_latest="1.0.0")
    # Act
    found = classify_untagged(published, version, NOW - timedelta(hours=hours), NOW, 1)
    # Assert
    assert found.klass == klass


# EOF
