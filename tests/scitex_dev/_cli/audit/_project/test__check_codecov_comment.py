"""PS-171: Codecov's comment on every pull request is switched off."""

import pytest

from scitex_dev._cli.audit._project._check_codecov_comment import check_codecov_comment
from scitex_dev._cli.audit._project._run_checks import run_checks
from scitex_dev._cli.audit._project._violation import Violation

OWN = "jobs:\n  t:\n    steps:\n      - uses: codecov/codecov-action@v5\n"
SHARED = "jobs:\n  t:\n    uses: scitex-ai/.github/.github/workflows/pytest-matrix.yml@v1\n"
FOR_OTHERS = "on:\n  workflow_call:\n" + OWN
BOTH = "on:\n  pull_request:\n  workflow_call:\n" + OWN
NONE = "jobs:\n  t:\n    steps:\n      # codecov is not used here\n      - run: pytest\n"


def _repo(root, workflow, config=None, name="codecov.yml"):
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "test.yml").write_text(workflow)
    if config is not None:
        (root / name).write_text(config)
    return root


@pytest.mark.parametrize("workflow", [OWN, SHARED, BOTH])
@pytest.mark.parametrize("config", [None, "", "coverage: {}\n", "comment:\n  layout: diff\n", "comment: true\n"])
def test_fires_when_codecov_may_comment(tmp_path, workflow, config):
    # Arrange
    repo, out = _repo(tmp_path, workflow, config), []
    # Act
    check_codecov_comment(repo, Violation, out)
    # Assert
    assert [v.rule for v in out] == ["PS-171"]


@pytest.mark.parametrize("name", ["codecov.yml", ".codecov.yml", ".github/codecov.yml"])
def test_silent_when_the_comment_is_off(tmp_path, name):
    # Arrange
    repo, out = _repo(tmp_path, OWN, "coverage: {}\ncomment: false\n", name), []
    # Act
    check_codecov_comment(repo, Violation, out)
    # Assert
    assert out == []


@pytest.mark.parametrize("workflow, config", [(NONE, None), (FOR_OTHERS, None), (OWN, "comment: [\n")])
def test_silent_without_uploads_or_with_an_unreadable_config(tmp_path, workflow, config):
    # Arrange
    repo, out = _repo(tmp_path, workflow, config), []
    # Act
    check_codecov_comment(repo, Violation, out)
    # Assert
    assert out == []


def test_the_audit_reports_it_as_a_warning(tmp_path):
    # Arrange
    repo, out = _repo(tmp_path, OWN), []
    # Act
    run_checks(repo, "demo", out, skip_mirror=True)
    # Assert
    assert [v.format().split(":")[0] for v in out if v.rule == "PS-171"] == [
        f"  [W] [PS-171 §1 codecov-comments-on-pull-requests] {repo / 'codecov.yml'}"
    ]
