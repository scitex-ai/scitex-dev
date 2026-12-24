"""The stdout of the hook command, per client."""

import json

import pytest

from scitex_dev.hooks.dispatch import notices_for_client


def test_claude_gets_the_notices_for_model_and_user():
    # Arrange
    payload = {"hook_event_name": "PreToolUse"}
    # Act
    answer = json.loads(notices_for_client(payload, ["one", "two"]))
    # Assert
    assert (
        answer["systemMessage"],
        answer["hookSpecificOutput"]["additionalContext"],
    ) == ("one\ntwo", "one\ntwo")


def test_claude_gets_no_permission_decision():
    # Arrange
    payload = {"hook_event_name": "PreToolUse"}
    # Act
    answer = notices_for_client(payload, ["one"])
    # Assert
    assert "permissionDecision" not in answer


@pytest.mark.parametrize(
    "payload, notices",
    [
        ({"hook_event_name": "PreToolUse"}, []),
        ({"hook_event_name": "pre_tool_call"}, ["one"]),
        ({"hook_event_name": "PostToolUse"}, ["one"]),
        ({}, ["one"]),
    ],
    ids=["no-notice", "hermes", "after-the-tool", "no-event"],
)
def test_every_other_case_leaves_stdout_empty(payload, notices):
    # Arrange
    expected = ""
    # Act
    answer = notices_for_client(payload, notices)
    # Assert
    assert answer == expected
