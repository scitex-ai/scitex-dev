"""``update-branch-protection`` against a program ``gh`` in a temporary folder.

The program answers from files and writes down what is sent. The real GitHub
is never asked.
"""

from __future__ import annotations

import json

import pytest

from .._sandbox import invoke, program

#: Answers from $ANSWERS/<name>; a missing file is an answer HTTP 502.
GH = """
method=$3 endpoint=$4
case "$method $endpoint" in
  "PUT "*) { echo "$endpoint"; cat; echo; } >> "$ANSWERS/sent"; echo '{}'; exit 0;;
  "DELETE "*) echo "$endpoint" >> "$ANSWERS/sent"; exit 0;;
  *check-runs*) name=checks;;
  */protection) name=protection-$(basename "$(dirname "$endpoint")");;
  *) name=branch-$(basename "$endpoint");;
esac
if [ -f "$ANSWERS/$name.absent" ]; then cat "$ANSWERS/$name.absent" >&2; exit 1; fi
if [ -f "$ANSWERS/$name" ]; then cat "$ANSWERS/$name"; exit 0; fi
echo 'gh: Server Error (HTTP 502)' >&2
exit 1
"""

NOT_PROTECTED = "gh: Branch not protected (HTTP 404)"

#: As GitHub answers GET .../protection (shortened).
CURRENT = {
    "required_status_checks": {
        "strict": True,
        "contexts": ["audit", "by-hand"],
        "checks": [{"context": "audit", "app_id": 1}, {"context": "by-hand", "app_id": None}],
    },
    "required_pull_request_reviews": {
        "url": "u",
        "dismiss_stale_reviews": True,
        "require_code_owner_reviews": False,
        "required_approving_review_count": 2,
        "dismissal_restrictions": {
            "users": [{"login": "someone", "id": 1}],
            "teams": [{"slug": "core", "id": 2}],
            "apps": [],
        },
    },
    "restrictions": {
        "users": [{"login": "someone", "id": 1}],
        "teams": [],
        "apps": [{"slug": "a-bot", "id": 3}],
    },
    "enforce_admins": {"url": "u", "enabled": True},
    "required_conversation_resolution": {"enabled": True},
    "allow_deletions": {"enabled": True},
}

ONE_UNREAD = pytest.mark.parametrize(
    "unread", ["checks", "branch-main", "protection-main.absent"]
)


@pytest.fixture
def github(tmp_path):
    """Both branches exist, one check is published, nothing is protected."""
    answers = tmp_path / "answers"
    answers.mkdir()
    (answers / "checks").write_text('{"check_runs": [{"name": "audit"}]}')
    for branch in ("develop", "main"):
        (answers / f"branch-{branch}").write_text("{}")
        (answers / f"protection-{branch}.absent").write_text(NOT_PROTECTED)
    return answers


def _protect_develop(github):
    (github / "protection-develop.absent").unlink()
    (github / "protection-develop").write_text(json.dumps(CURRENT))


def _run(tmp_path, github, *argv, command="update-branch-protection"):
    path = program(tmp_path, "gh", GH)
    return invoke(tmp_path, command, "pkg-a", *argv, ANSWERS=str(github), **path)


def _sent(github):
    """[(endpoint, body)] of every PUT."""
    file = github / "sent"
    lines = file.read_text().splitlines() if file.exists() else []
    return [(e, json.loads(b)) for e, b in zip(lines[::2], lines[1::2])]


def test_an_unprotected_branch_gets_the_policy(tmp_path, github):
    # Arrange
    argv = ["--branch", "develop", "--yes"]
    # Act
    _run(tmp_path, github, *argv)
    # Assert
    assert _sent(github)[0][1]["required_status_checks"]["contexts"] == ["audit"]


@ONE_UNREAD
def test_nothing_is_sent_when_one_setting_cannot_be_read(tmp_path, github, unread):
    # Arrange
    (github / unread).unlink()
    # Act
    _run(tmp_path, github, "--yes")
    # Assert
    assert _sent(github) == []


@ONE_UNREAD
def test_a_setting_that_cannot_be_read_ends_with_exit_1(tmp_path, github, unread):
    # Arrange
    (github / unread).unlink()
    # Act
    result = _run(tmp_path, github, "--yes")
    # Assert
    assert result.exit_code == 1


def test_an_answer_that_is_no_json_sends_nothing(tmp_path, github):
    # Arrange
    (github / "checks").write_text("<html>busy</html>")
    # Act
    _run(tmp_path, github, "--yes")
    # Assert
    assert _sent(github) == []


def test_not_found_without_more_is_not_taken_for_unprotected(tmp_path, github):
    # Arrange — GitHub says this to a login that may not look.
    (github / "protection-develop.absent").write_text("gh: Not Found (HTTP 404)")
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    assert _sent(github) == []


def test_the_minimal_baseline_also_stops_when_it_cannot_read(tmp_path, github):
    # Arrange
    (github / "protection-develop.absent").unlink()
    # Act
    _run(tmp_path, github, "--branch", "develop", "--deletion-only", "--yes")
    # Assert
    assert _sent(github) == []


def test_the_minimal_baseline_keeps_the_required_checks(tmp_path, github):
    # Arrange
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--deletion-only", "--yes")
    # Assert
    checks = [{"context": "audit", "app_id": 1}, {"context": "by-hand", "app_id": -1}]
    kept = {"strict": True, "checks": checks}
    assert _sent(github)[0][1]["required_status_checks"] == kept


def test_the_minimal_baseline_does_not_free_the_admins(tmp_path, github):
    # Arrange
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--deletion-only", "--yes")
    # Assert
    assert _sent(github)[0][1]["enforce_admins"] is True


def test_no_published_check_keeps_the_required_checks(tmp_path, github):
    # Arrange
    _protect_develop(github)
    (github / "checks").write_text('{"check_runs": []}')
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    checks = [{"context": "audit", "app_id": 1}, {"context": "by-hand", "app_id": -1}]
    kept = {"strict": True, "checks": checks}
    assert _sent(github)[0][1]["required_status_checks"] == kept


def test_a_check_of_the_policy_stays_tied_to_its_app(tmp_path, github):
    # Arrange — "audit" is published, so the policy itself names it.
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    tied = {"strict": False, "checks": [{"context": "audit", "app_id": 1}]}
    assert _sent(github)[0][1]["required_status_checks"] == tied


def test_review_rules_are_sent_along(tmp_path, github):
    # Arrange
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    assert _sent(github)[0][1]["required_pull_request_reviews"] == {
        "dismiss_stale_reviews": True,
        "require_code_owner_reviews": False,
        "required_approving_review_count": 2,
        "dismissal_restrictions": {
            "users": ["someone"],
            "teams": ["core"],
            "apps": [],
        },
    }


def test_push_restrictions_are_sent_along(tmp_path, github):
    # Arrange
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    kept = {"users": ["someone"], "teams": [], "apps": ["a-bot"]}
    assert _sent(github)[0][1]["restrictions"] == kept


def test_a_switch_the_policy_does_not_rule_stays_on(tmp_path, github):
    # Arrange
    _protect_develop(github)
    # Act
    _run(tmp_path, github, "--branch", "develop", "--yes")
    # Assert
    assert _sent(github)[0][1].get("required_conversation_resolution") is True


def test_a_repository_without_develop_still_gets_main(tmp_path, github):
    # Arrange
    (github / "branch-develop.absent").write_text("gh: Branch not found (HTTP 404)")
    (github / "checks.absent").write_text(
        "gh: No commit found for SHA: develop (HTTP 422)"
    )
    # Act
    _run(tmp_path, github, "--yes")
    # Assert
    main = "repos/example/pkg-a/branches/main/protection"
    assert [endpoint for endpoint, _body in _sent(github)] == [main]


def test_unset_ends_with_exit_1_when_the_branch_cannot_be_read(tmp_path, github):
    # Arrange
    (github / "branch-main").unlink()
    # Act
    result = _run(tmp_path, github, "--yes", command="unset-branch-protection")
    # Assert
    assert result.exit_code == 1
