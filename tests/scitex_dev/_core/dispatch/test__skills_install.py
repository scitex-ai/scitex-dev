"""`install_package_skills`: one package into the layout, fake HOME in tmp_path."""

from __future__ import annotations

import json
import os

import pytest
from scitex_dev.cli import install_package_skills


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "skills").mkdir(parents=True)
    saved = {key: os.environ.get(key) for key in ("HOME", "SCITEX_DIR")}
    os.environ["HOME"] = str(home)
    os.environ.pop("SCITEX_DIR", None)
    yield home
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_install_writes_public_side(home):
    # Arrange
    skill = home / ".scitex/skills/dev/public/scitex-dev/SKILL.md"
    # Act
    code = install_package_skills("scitex-dev", no_link=True)
    # Assert
    assert (code, skill.is_file()) == (0, True)


def test_install_links_claude_harness_through_agents_hub(home):
    # Arrange
    link = home / ".claude" / "skills" / "scitex-dev"
    hub = home / ".agents" / "skills" / "scitex-dev"
    # Act
    install_package_skills("scitex-dev", no_link=True)
    # Assert
    assert (os.readlink(link), hub.resolve()) == (
        str(hub),
        home / ".scitex/skills/dev/public/scitex-dev",
    )


def test_no_harness_links_leaves_claude_untouched(home):
    # Arrange
    link = home / ".claude" / "skills" / "scitex-dev"
    # Act
    install_package_skills("scitex-dev", no_link=True, harness_links=False)
    # Assert
    assert link.is_symlink() is False


def test_dry_run_reports_package_and_writes_nothing(home, capsys):
    # Arrange
    capsys.readouterr()
    # Act
    code = install_package_skills("scitex-dev", dry_run=True, as_json=True)
    payload = json.loads(capsys.readouterr().out)
    # Assert
    assert (code, "scitex-dev" in payload["packages"], (home / ".scitex").exists()) == (
        0,
        True,
        False,
    )


def test_install_repoints_old_store_slot(home):
    # Arrange
    legacy = home / ".scitex" / "dev" / "skills"
    legacy.mkdir(parents=True)
    (legacy / "scitex-dev").symlink_to(home, target_is_directory=True)
    # Act
    install_package_skills("scitex-dev", no_link=True)
    # Assert
    assert (legacy / "scitex-dev").resolve() == (
        home / ".scitex/skills/dev/public/scitex-dev"
    )
