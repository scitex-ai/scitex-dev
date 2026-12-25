"""Translate GitHub's answer into the body of the next PUT (pure functions)."""

from __future__ import annotations

from scitex_dev._cli.ecosystem._cmds._branch_protection._keep import keep_current

BODY = {
    "required_status_checks": {"strict": False, "contexts": ["audit"]},
    "enforce_admins": False,
    "required_pull_request_reviews": None,
    "restrictions": None,
}


def test_nothing_set_today_leaves_the_body_as_it_is():
    # Arrange
    current = {}
    # Act
    merged = keep_current(BODY, current, keep_switches=True)
    # Assert
    assert merged == BODY


def test_required_checks_of_the_policy_win_when_it_names_any():
    # Arrange
    current = {"required_status_checks": {"strict": True, "contexts": ["old"]}}
    # Act
    merged = keep_current(BODY, current, keep_switches=False)
    # Assert
    assert merged["required_status_checks"] == BODY["required_status_checks"]


def test_the_policy_decides_about_admins_without_keep_switches():
    # Arrange
    current = {"enforce_admins": {"enabled": True}}
    # Act
    merged = keep_current(BODY, current, keep_switches=False)
    # Assert
    assert merged["enforce_admins"] is False


def test_checks_named_only_with_their_app_are_kept_by_name():
    # Arrange
    body = {**BODY, "required_status_checks": None}
    current = {"required_status_checks": {"checks": [{"context": "x", "app_id": 1}]}}
    # Act
    merged = keep_current(body, current, keep_switches=False)
    # Assert
    assert merged["required_status_checks"]["contexts"] == ["x"]


def test_a_restriction_to_nobody_stays_a_restriction():
    # Arrange
    current = {"restrictions": {"users": [], "teams": [], "apps": []}}
    # Act
    merged = keep_current(BODY, current, keep_switches=False)
    # Assert
    assert merged["restrictions"] == {"users": [], "teams": [], "apps": []}
