#!/usr/bin/env python3
"""The managed .scitex/.gitignore block tracks private skills, never public ones."""

from __future__ import annotations

import subprocess
from pathlib import Path

from scitex_dev.home import ensure_dotscitex_managed_by_git


def _seed_skills(home: Path) -> None:
    skills = home / ".scitex" / "skills" / "orochi"
    private = skills / "private" / "scitex-orochi-private"
    public = skills / "public" / "scitex-orochi"
    for directory in (private, public, private / "__pycache__"):
        directory.mkdir(parents=True)
    (private / "SKILL.md").write_text("# private\n")
    (private / "helper.py").write_text("x = 1\n")
    (private / "__pycache__" / "helper.cpython-312.pyc").write_bytes(b"\0")
    (private / "stale.pyc").write_bytes(b"\0")
    (public / "SKILL.md").write_text("# generated\n")


def _tracked(home: Path) -> set[str]:
    proc = subprocess.run(
        ["git", "-C", str(home / ".scitex"), "ls-files"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return set(proc.stdout.split())


def test_private_skill_source_is_tracked(tmp_path):
    # Arrange
    _seed_skills(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(tmp_path)
    # Assert
    assert "skills/orochi/private/scitex-orochi-private/SKILL.md" in _tracked(tmp_path)


def test_private_skill_helper_is_tracked(tmp_path):
    # Arrange
    _seed_skills(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(tmp_path)
    # Assert
    assert "skills/orochi/private/scitex-orochi-private/helper.py" in _tracked(tmp_path)


def test_generated_public_side_is_ignored(tmp_path):
    # Arrange
    _seed_skills(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(tmp_path)
    # Assert
    assert not any(p.startswith("skills/orochi/public/") for p in _tracked(tmp_path))


def test_skill_bytecode_is_ignored(tmp_path):
    # Arrange
    _seed_skills(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(tmp_path)
    # Assert
    assert not any(p.endswith(".pyc") for p in _tracked(tmp_path))


def test_managed_block_lists_skill_rules(tmp_path):
    # Arrange
    rules = (
        "!skills/*/private/**",
        "skills/*/public/",
        "skills/**/__pycache__/",
        "skills/**/*.pyc",
    )
    # Act
    ensure_dotscitex_managed_by_git(tmp_path, commit=False)
    text = (tmp_path / ".scitex" / ".gitignore").read_text()
    # Assert
    assert all(rule in text.splitlines() for rule in rules)
