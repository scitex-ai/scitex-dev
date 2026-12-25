#!/usr/bin/env python3
"""``failed_packages`` lists what a sync did not do."""

from scitex_dev._sync._local import failed_packages


def test_failed_packages_names_errors_and_dead_hosts():
    # Arrange
    results = {
        "h1": {"a": {"status": "ok"}, "b": {"status": "error"}},
        "h2": {"error": "no route"},
        "h3": {"a": {"status": "skipped_ahead"}, "c": {"status": "timeout"}},
    }
    # Act
    failed = failed_packages(results)
    # Assert
    assert failed == ["h1/b", "h2", "h3/c"]


# EOF
