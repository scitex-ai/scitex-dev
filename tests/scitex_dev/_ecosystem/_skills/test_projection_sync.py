"""Installed skill copies are compared with the package installed here."""

import json
import shutil

import pytest
from scitex_dev._ecosystem._skills.projection_sync import (
    _local_skill_dirs,
    projection_status,
    sync_projections,
)


@pytest.fixture
def scitex_dev_skill():
    """(skill name, source dir) of one skill shipped by scitex-dev itself."""
    dirs = _local_skill_dirs("scitex-dev")
    if not dirs:
        pytest.skip("scitex-dev skills not discoverable in this environment")
    name = sorted(dirs)[0]
    return name, dirs[name]


def _layout(root, owner, name, source, copy_from=None):
    public = root / owner / "public"
    public.mkdir(parents=True)
    (public / ".scitex-skills.json").write_text(
        json.dumps({"skills": [{"name": name, "owner": owner, "source": str(source)}]})
    )
    if copy_from is not None:
        shutil.copytree(copy_from, public / name)
    return public / name


def test_copy_equal_to_the_installed_package_is_current(tmp_path, scitex_dev_skill):
    # Arrange
    name, source = scitex_dev_skill
    _layout(tmp_path, "scitex-dev", name, source, copy_from=source)
    # Act
    (record,) = projection_status(root=tmp_path)
    # Assert
    assert record["status"] == "current"


def test_copy_with_old_text_is_stale(tmp_path, scitex_dev_skill):
    # Arrange
    name, source = scitex_dev_skill
    copy = _layout(tmp_path, "scitex-dev", name, source, copy_from=source)
    (copy / "SKILL.md").write_text("old")
    # Act
    (record,) = projection_status(root=tmp_path)
    # Assert
    assert record["status"] == "stale"


def test_copy_missing_a_new_leaf_is_stale(tmp_path, scitex_dev_skill):
    # Arrange
    name, source = scitex_dev_skill
    copy = _layout(tmp_path, "scitex-dev", name, source, copy_from=source)
    sorted(p for p in copy.rglob("*.md") if p.name != "SKILL.md")[-1].unlink()
    # Act
    (record,) = projection_status(root=tmp_path)
    # Assert
    assert record["status"] == "stale"


def test_copy_of_a_package_not_installed_here_is_not_judged(tmp_path):
    # Arrange
    _layout(tmp_path, "no-such-dist", "ghost", tmp_path / "x", copy_from=None)
    # Act
    (record,) = projection_status(root=tmp_path)
    # Assert
    assert record["status"] == "not-installed-here"


def test_package_filter_selects_one_owner(tmp_path, scitex_dev_skill):
    # Arrange
    name, source = scitex_dev_skill
    _layout(tmp_path, "scitex-dev", name, source, copy_from=source)
    _layout(tmp_path, "no-such-dist", "ghost", tmp_path / "x")
    # Act
    owners = {r["owner"] for r in projection_status("scitex_dev", root=tmp_path)}
    # Assert
    assert owners == {"scitex-dev"}


def test_dry_run_sync_reports_without_changing_the_copy(tmp_path, scitex_dev_skill):
    # Arrange
    name, source = scitex_dev_skill
    copy = _layout(tmp_path, "scitex-dev", name, source, copy_from=source)
    (copy / "SKILL.md").write_text("old")
    # Act
    (record,) = sync_projections(dry_run=True, root=tmp_path)
    # Assert
    assert (record["action"], (copy / "SKILL.md").read_text()) == (
        "would-refresh",
        "old",
    )
