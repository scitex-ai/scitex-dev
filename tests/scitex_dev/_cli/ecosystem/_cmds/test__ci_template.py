"""``ecosystem ci-template apply``: ``--dry-run --yes`` is a preview."""

from __future__ import annotations

from ._sandbox import invoke, make_repo, program


def _preview(tmp_path):
    _origin, work = make_repo(tmp_path)
    (work / "pyproject.toml").write_text("[project]\nname = 'pkg-a'\n")
    offline = program(tmp_path, "gh", "echo offline >&2; exit 1\n")
    argv = [str(work), "--skip-required-check-gate", "--dry-run", "--yes"]
    return work, invoke(work, "ci-template", "apply", *argv, **offline)


def test_dry_run_with_yes_is_no_error(tmp_path):
    # Arrange
    folder = tmp_path
    # Act
    _work, result = _preview(folder)
    # Assert
    assert result.exit_code == 0, result.output


def test_dry_run_with_yes_writes_no_workflow(tmp_path):
    # Arrange
    folder = tmp_path
    # Act
    work, _result = _preview(folder)
    # Assert
    assert not (work / ".github").exists()
