"""Run the actual release-note step against owned changelog sections."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/pypi-publish-and-github-release-on-tag.yml"


@pytest.fixture
def release_notes_step():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    return next(
        step["run"]
        for step in workflow["jobs"]["prove"]["steps"]
        if step.get("id") == "commit"
    )


@pytest.mark.parametrize(
    "changelog, expected",
    [
        (
            "## [Unreleased]\n- Pending.\n\n"
            "## [0.62.29] - 2026-11-12\n- Preserve hooks.\n\n"
            "## [0.62.28] - 2026-11-12\n- Older.\n",
            "- Preserve hooks.",
        ),
        (
            "## [0X62Y29] - 2026-11-12\n- Wrong dotted match.\n\n"
            "## [0.62.29] - 2026-11-12\n- Exact release.\n\n"
            "## [0.62.290] - 2026-11-12\n- Wrong prefix.\n",
            "- Exact release.",
        ),
        (
            "## [0.62.290] - 2026-11-12\n- Longer version.\n\n"
            "## [0.62.29] - 2026-11-12\n- Requested version.\n",
            "- Requested version.",
        ),
        (
            "## [Unreleased]\n- Pending.\n",
            None,
        ),
    ],
)
def test_release_notes_selects_literal_heading(
    tmp_path, release_notes_step, changelog, expected
):
    # Arrange
    (tmp_path / "CHANGELOG.md").write_text(changelog)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.62.29"\n')
    # Supply first-parent evidence from a real, disposable repository.
    git_env = {
        "PATH": os.defpath,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Release notes fixture",
        "GIT_AUTHOR_EMAIL": "notes@example.invalid",
        "GIT_COMMITTER_NAME": "Release notes fixture",
        "GIT_COMMITTER_EMAIL": "notes@example.invalid",
    }
    for args in (
        ("init", "-q"),
        ("commit", "--allow-empty", "-qm", "Release fixture"),
        ("update-ref", "refs/remotes/origin/main", "HEAD"),
    ):
        subprocess.run(["git", "-C", str(tmp_path), *args], env=git_env, check=True)
    # The release machine has python3 in /usr/bin. The test image has it only
    # under /opt, so the step gets the interpreter that runs this test.
    tools = tmp_path / "tools"
    tools.mkdir()
    python3 = tools / "python3"
    python3.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    python3.chmod(0o755)
    output = tmp_path / "output"
    environment = {
        **git_env,
        "PATH": f"{tools}:{os.defpath}",
        "TAG": "v0.62.29",
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_OUTPUT": str(output),
    }

    # Act
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", release_notes_step],
        cwd=tmp_path,
        env=environment,
        text=True,
        capture_output=True,
        timeout=10,
    )

    # Assert
    notes = tmp_path / "notes/notes.md"
    written = notes.read_text().strip() if notes.exists() else "no notes file"
    observed = (result.returncode, written, output.exists())
    assert observed == ((1, "", False) if expected is None else (0, expected, True)), result.stderr
