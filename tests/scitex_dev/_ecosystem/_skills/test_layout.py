"""One-root skill layout planning and application on a real tmp filesystem."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from scitex_dev._ecosystem._skills.layout import (
    LEGACY_SHIM_MARKER,
    apply,
    plan_harness_links,
    plan_legacy_shim,
    plan_private,
    short_name,
)
from scitex_dev.skill_registry import MANIFEST_NAME


def _skill(root: Path, pkg: str, side: str, name: str) -> Path:
    path = root / pkg / side / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"# {name}\n")
    return path


@pytest.fixture
def home(tmp_path) -> Path:
    (tmp_path / ".claude" / "skills").mkdir(parents=True)
    return tmp_path


@pytest.fixture
def root(home) -> Path:
    return home / ".scitex" / "skills"


@pytest.mark.parametrize(
    "distribution, expected",
    [("scitex-io", "io"), ("scitex_orochi", "orochi"), ("figrecipe", "figrecipe")],
)
def test_short_name_drops_scitex_prefix(distribution, expected):
    # Arrange
    # Act
    result = short_name(distribution)
    # Assert
    assert result == expected


def _kinds(actions, harness=".claude"):
    return [a.kind for a in actions if f"/{harness}/" in str(a.path)]


def test_public_skill_is_linked_into_hub_and_claude_chains_to_it(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    hub = home / ".agents" / "skills" / "scitex-io"
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert (
        os.readlink(hub),
        os.readlink(home / ".claude" / "skills" / "scitex-io"),
    ) == (str(target), str(hub))


def test_hub_is_created_when_absent(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert (home / ".agents" / "skills" / "scitex-io").resolve() == target


def test_direct_claude_link_into_tree_is_rechained_through_hub(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    link = home / ".claude" / "skills" / "scitex-io"
    link.symlink_to(target)
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions), os.readlink(link)) == (
        ["relink"],
        str(home / ".agents" / "skills" / "scitex-io"),
    )


def test_nothing_is_written_into_codex(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    codex = home / ".codex" / "skills"
    codex.mkdir(parents=True)
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert list(codex.iterdir()) == []


def test_codex_duplicate_of_hub_entry_is_retired(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    codex = home / ".codex" / "skills"
    codex.mkdir(parents=True)
    (codex / "scitex-io").symlink_to(target)
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions, ".codex"), os.path.lexists(codex / "scitex-io")) == (
        ["unlink-retired"],
        False,
    )


def test_codex_entries_the_hub_does_not_cover_are_kept(home, root, tmp_path):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    foreign = tmp_path / "foreign-io"
    foreign.mkdir()
    codex = home / ".codex" / "skills"
    (codex / ".system").mkdir(parents=True)
    (codex / "scitex-io").symlink_to(foreign)
    (codex / "codex-only").symlink_to(foreign)
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions, ".codex"), sorted(p.name for p in codex.iterdir())) == (
        [],
        [".system", "codex-only", "scitex-io"],
    )


def test_stale_claude_link_to_owned_hub_entry_is_pruned(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    hub = home / ".agents" / "skills"
    hub.mkdir(parents=True)
    (hub / "gone").symlink_to(root / "io" / "public" / "gone")
    stale = home / ".claude" / "skills" / "gone"
    stale.symlink_to(hub / "gone")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert (os.path.lexists(stale), os.path.lexists(hub / "gone")) == (False, False)


def test_claude_link_to_unowned_hub_entry_is_kept(home, root, tmp_path):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    hub = home / ".agents" / "skills"
    hub.mkdir(parents=True)
    (hub / "dotfiles-skill").symlink_to(tmp_path)
    kept = home / ".claude" / "skills" / "dotfiles-skill"
    kept.symlink_to(hub / "dotfiles-skill")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert (kept.is_symlink(), (hub / "dotfiles-skill").is_symlink()) == (True, True)


def test_harnesses_without_hub_link_straight_into_tree(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    # Act
    apply(plan_harness_links(root, home, harnesses=(".claude",)))
    # Assert
    assert (
        os.readlink(home / ".claude" / "skills" / "scitex-io"),
        (home / ".agents").exists(),
    ) == (str(target), False)


def test_absent_harness_gets_no_links(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert not (home / ".codex").exists()


def test_private_skill_is_linked_too(home, root):
    # Arrange
    target = _skill(root, "orochi", "private", "scitex-orochi-private")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert (home / ".claude" / "skills" / "scitex-orochi-private").resolve() == target


def test_real_directory_in_harness_is_a_conflict_and_kept(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    real = home / ".claude" / "skills" / "scitex-io"
    real.mkdir()
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions), real.is_symlink()) == (["conflict"], False)


def test_foreign_symlink_is_a_conflict_and_kept(home, root, tmp_path):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()
    link = home / ".claude" / "skills" / "scitex-io"
    link.symlink_to(foreign)
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions), link.resolve()) == (["conflict"], foreign)


@pytest.mark.parametrize(
    "legacy",
    ["dev/skills/scitex-orochi-private", "orochi/shared/skills/scitex-orochi-private"],
)
def test_symlink_into_old_skill_home_is_relinked(home, root, legacy):
    # Arrange
    target = _skill(root, "orochi", "private", "scitex-orochi-private")
    link = home / ".claude" / "skills" / "scitex-orochi-private"
    link.symlink_to(home / ".scitex" / legacy)
    # Act
    actions = plan_harness_links(root, home)
    apply(actions)
    # Assert
    assert (_kinds(actions), link.resolve()) == (["relink"], target)


def test_owned_link_to_removed_skill_is_pruned(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    stale = home / ".claude" / "skills" / "gone"
    stale.symlink_to(root / "io" / "public" / "gone")
    # Act
    apply(plan_harness_links(root, home))
    # Assert
    assert not stale.is_symlink()


def test_duplicate_skill_name_is_a_conflict(home, root):
    # Arrange
    _skill(root, "io", "public", "same")
    _skill(root, "dev", "private", "same")
    # Act
    actions = plan_harness_links(root, home)
    # Assert
    assert [a.kind for a in actions] == ["conflict", "conflict"]


def test_rerun_is_idempotent(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    apply(plan_harness_links(root, home))
    # Act
    actions = plan_harness_links(root, home)
    # Assert
    assert [a.kind for a in actions] == ["ok", "ok"]


def test_private_skills_are_reported(root):
    # Arrange
    _skill(root, "ywatanabe", "private", "ywatanabe-email-notify")
    _skill(root, "io", "public", "scitex-io")
    # Act
    actions = plan_private(root)
    # Assert
    assert [a.detail for a in actions] == ["ywatanabe/private/ywatanabe-email-notify"]


def test_managed_old_store_becomes_shim(home, root):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    legacy = home / ".scitex" / "dev" / "skills"
    (legacy / "scitex-io").mkdir(parents=True)
    (legacy / MANIFEST_NAME).write_text("{}")
    # Act
    apply(plan_legacy_shim(root))
    backups = list(legacy.parent.glob("skills.legacy-*"))
    # Assert
    assert (
        (legacy / "scitex-io").resolve(),
        (legacy / LEGACY_SHIM_MARKER).is_file(),
        len(backups),
    ) == (target, True, 1)


def test_unmanaged_old_store_symlink_is_repointed(home, root, tmp_path):
    # Arrange
    target = _skill(root, "io", "public", "scitex-io")
    legacy = home / ".scitex" / "dev" / "skills"
    legacy.mkdir(parents=True)
    (legacy / "scitex-io").symlink_to(tmp_path / "old-source")
    # Act
    apply(plan_legacy_shim(root))
    # Assert
    assert (legacy / "scitex-io").resolve() == target


def test_unmanaged_old_store_real_entry_is_kept(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    legacy = home / ".scitex" / "dev" / "skills"
    (legacy / "scitex-io").mkdir(parents=True)
    # Act
    actions = plan_legacy_shim(root)
    apply(actions)
    # Assert
    assert (
        [a.kind for a in actions if a.kind == "conflict"],
        (legacy / "scitex-io").is_symlink(),
    ) == (["conflict"], False)


def test_missing_old_store_creates_no_shim(home, root):
    # Arrange
    _skill(root, "io", "public", "scitex-io")
    # Act
    actions = plan_legacy_shim(root)
    # Assert
    assert actions == []
