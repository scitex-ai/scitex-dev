"""`skills install` default layout and `skills audit-layout`, fake HOME in tmp_path."""

from __future__ import annotations

import json
import os
import subprocess

import click
import pytest
from click.testing import CliRunner

from scitex_dev._cli.skills._manage._audit_layout_cmd import register as reg_audit
from scitex_dev._cli.skills._manage._helpers import _require_untracked_destination
from scitex_dev._cli.skills._manage._install_cmd import register as reg_install


@pytest.fixture
def cli():
    @click.group()
    def skills():
        pass

    reg_install(skills)
    reg_audit(skills)
    return skills


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "skills").mkdir(parents=True)
    (home / ".codex" / "skills").mkdir(parents=True)
    saved = {key: os.environ.get(key) for key in ("HOME", "SCITEX_DIR")}
    os.environ["HOME"] = str(home)
    os.environ.pop("SCITEX_DIR", None)
    yield home
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _install(cli, *flags):
    return CliRunner().invoke(
        cli, ["install", "--package", "scitex-dev", "--no-link", "--json", *flags]
    )


def test_dry_run_plans_links_and_writes_nothing(cli, home):
    # Arrange
    # Act
    result = _install(cli, "--dry-run")
    payload = json.loads(result.stdout)
    kinds = {a["kind"] for a in payload["actions"]}
    # Assert
    assert (result.exit_code, "link" in kinds, (home / ".scitex").exists()) == (
        0,
        True,
        False,
    )


def test_install_writes_public_side(cli, home):
    # Arrange
    # Act
    result = _install(cli)
    # Assert
    assert (
        result.exit_code,
        (home / ".scitex/skills/dev/public/scitex-dev/SKILL.md").is_file(),
    ) == (0, True)


def test_install_links_hub_and_chains_claude_through_it(cli, home):
    # Arrange
    hub = home / ".agents" / "skills" / "scitex-dev"
    # Act
    _install(cli)
    # Assert
    assert (
        os.readlink(hub),
        os.readlink(home / ".claude" / "skills" / "scitex-dev"),
    ) == (str(home / ".scitex/skills/dev/public/scitex-dev"), str(hub))


def test_install_writes_nothing_into_codex(cli, home):
    # Arrange
    # Act
    _install(cli)
    # Assert
    assert list((home / ".codex" / "skills").iterdir()) == []


def test_install_turns_managed_old_store_into_shim(cli, home):
    # Arrange
    legacy = home / ".scitex" / "dev" / "skills"
    CliRunner().invoke(
        cli,
        ["install", "--directory", str(legacy), "--package", "scitex-dev", "--no-link"],
    )
    # Act
    _install(cli)
    # Assert
    assert (legacy / "scitex-dev").resolve() == (
        home / ".scitex/skills/dev/public/scitex-dev"
    )


def test_second_install_is_clean(cli, home):
    # Arrange
    _install(cli)
    # Act
    payload = json.loads(_install(cli).stdout)
    # Assert
    assert (payload["ok"], payload["conflicts"]) == (True, 0)


def test_audit_layout_on_custom_root_with_allow(cli, tmp_path):
    # Arrange
    root = tmp_path / "dotfiles-scitex"
    (root / "agent-container/.agents/skills/me").mkdir(parents=True)
    (root / "agent-container/.agents/skills/me/SKILL.md").write_text("# me\n")
    # Act
    result = CliRunner().invoke(
        cli,
        [
            "audit-layout",
            "--root",
            str(root),
            "--allow",
            "agent-container/.agents",
            "--json",
        ],
    )
    # Assert
    assert (result.exit_code, json.loads(result.stdout)["ok"]) == (0, True)


def test_audit_layout_fails_on_stray_skill(cli, tmp_path):
    # Arrange
    (tmp_path / "orochi/shared/skills/x").mkdir(parents=True)
    (tmp_path / "orochi/shared/skills/x/SKILL.md").write_text("# x\n")
    # Act
    result = CliRunner().invoke(cli, ["audit-layout", "--root", str(tmp_path)])
    # Assert
    assert (result.exit_code, "SL-001" in result.stdout) == (1, True)


def _git_repo(path, ignore):
    subprocess.run(["git", "init", "-q", str(path)], check=True, timeout=60)
    (path / ".gitignore").write_text(ignore)


def test_ignored_destination_inside_git_checkout_is_accepted(tmp_path):
    # Arrange
    _git_repo(tmp_path, "skills/*/public/\n")
    destination = tmp_path / "skills" / "dev" / "public"
    # Act
    result = _require_untracked_destination(destination)
    # Assert
    assert result == destination


def test_tracked_destination_inside_git_checkout_is_refused(tmp_path):
    # Arrange
    _git_repo(tmp_path, "")
    destination = tmp_path / "skills" / "dev" / "public"
    # Act
    # Assert
    with pytest.raises(click.ClickException, match="not ignored"):
        _require_untracked_destination(destination)
