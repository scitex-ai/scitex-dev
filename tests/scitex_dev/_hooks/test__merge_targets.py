"""Which pull requests a shell command would merge."""

from __future__ import annotations

import pytest
from scitex_dev._hooks._merge_targets import merge_targets

TARGET = [("scitex-ai/scitex-dev", "12")]


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 12 --repo scitex-ai/scitex-dev --merge",
        "gh pr merge --merge -R scitex-ai/scitex-dev 12",
        "gh pr merge 12 --repo=scitex-ai/scitex-dev",
        "gh pr merge 12 -Rscitex-ai/scitex-dev",
        "gh pr -R scitex-ai/scitex-dev merge 12",
        "gh pr merge --subject 'fix 7' 12 -R scitex-ai/scitex-dev",
        "gh pr merge https://github.com/scitex-ai/scitex-dev/pull/12 --squash",
        "gh pr merge 12 \\\n  --repo scitex-ai/scitex-dev",
        "gh api -X PUT repos/scitex-ai/scitex-dev/pulls/12/merge -f sha=abc",
        "gh api --method=PUT /repos/scitex-ai/scitex-dev/pulls/12/merge",
        "cd /x && GH_TOKEN=y timeout 60 gh pr merge 12 -R scitex-ai/scitex-dev | tail",
        "echo 1 # it's a note\ngh pr merge 12 -R scitex-ai/scitex-dev",
        "bash -lc 'gh pr merge 12 -R scitex-ai/scitex-dev'",
        'out="$(gh pr merge 12 -R scitex-ai/scitex-dev)"',
        "/usr/bin/gh pr merge 12 -R scitex-ai/scitex-dev 2>&1",
    ],
)
def test_the_pull_request_of_a_merge_is_named(command):
    # Arrange
    expected = TARGET
    # Act
    found = merge_targets(command)
    # Assert
    assert found == expected


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "gh pr view 12 --repo scitex-ai/scitex-dev",
        "gh pr merge --help",
        "gh pr merge 12 -R scitex-ai/scitex-dev --disable-auto",
        "gh api repos/scitex-ai/scitex-dev/pulls/12/merge",
        "git -C /x commit -m 'docs: how gh pr merge 12 is gated'",
        "rg 'gh pr merge' docs",
        "# gh pr merge 12",
    ],
)
def test_a_command_that_merges_no_pull_request_names_none(command):
    # Arrange
    expected = []
    # Act
    found = merge_targets(command)
    # Assert
    assert found == expected


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge",
        "gh pr merge 12",
        "gh pr merge my-branch -R scitex-ai/scitex-dev",
        "gh pr merge $N --repo scitex-ai/scitex-dev",
        'gh pr merge 12 --repo "$REPO"',
        "gh api -X PUT repos/$REPO/pulls/12/merge",
        "gh api -X PUT repos/{owner}/{repo}/pulls/12/merge",
        "gh pr merge 12 --repo 'scitex-ai/scitex-dev",
    ],
)
def test_a_merge_that_cannot_be_named_is_not_taken_for_none(command):
    # Arrange
    unknown = [""]
    # Act
    found = [repo for repo, _reason in merge_targets(command)]
    # Assert
    assert found == unknown


def test_every_merge_of_one_command_is_named():
    # Arrange
    command = "gh pr merge 1 -R a/b && gh pr merge 2 -R c/d; gh pr merge 3 -R e/f"
    # Act
    found = merge_targets(command)
    # Assert
    assert found == [("a/b", "1"), ("c/d", "2"), ("e/f", "3")]
