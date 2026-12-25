"""A rename that would lose something is refused before anything is touched."""

import os
import subprocess

import pytest

from scitex_dev.rename import execute_rename, preview_rename
from scitex_dev.rename.config import RenameConfig
from scitex_dev.rename.plan import plan_rename


def _apply(directory, pattern, replacement, **options):
    return execute_rename(
        pattern,
        replacement,
        directory=str(directory),
        uncommitted_check_fn=lambda _dir: False,
        safety_check_fn=lambda _dir: None,
        **options,
    )


def _snapshot(root):
    return {
        str(p.relative_to(root)): os.readlink(p) if p.is_symlink() else p.read_text()
        for p in sorted(root.rglob("*"))
        if p.is_symlink() or p.is_file()
    }


@pytest.fixture
def three_plots(tmp_path):
    for number in (1, 2, 3):
        (tmp_path / f"plot_v{number}.py").write_text(f"version {number}\n")
    return tmp_path


def test_several_files_with_one_new_name_are_refused(three_plots):
    # Arrange
    before = _snapshot(three_plots)
    # Act
    _apply(three_plots, r"_v\d", "", regex=True)
    # Assert
    assert _snapshot(three_plots) == before


def test_preview_names_all_sources_of_one_new_name(three_plots):
    # Arrange
    expected = [str(three_plots / f"plot_v{number}.py") for number in (1, 2, 3)]
    # Act
    result = preview_rename(r"_v\d", "", directory=str(three_plots), regex=True)
    # Assert
    assert [item["sources"] for item in result.collisions] == [expected]


@pytest.fixture
def two_apps(tmp_path):
    for name, text in (("old_app", "stale copy\n"), ("new_app", "the live data\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "data.db").write_text(text)
        (tmp_path / name / "__init__.py").write_text("")
    return tmp_path


def test_merge_that_would_replace_a_file_is_refused(two_apps):
    # Arrange
    before = _snapshot(two_apps)
    # Act
    _apply(two_apps, "old_app", "new_app")
    # Assert
    assert _snapshot(two_apps) == before


def test_refused_merge_names_the_file(two_apps):
    # Arrange
    expected = str(two_apps / "new_app" / "data.db")
    # Act
    result = _apply(two_apps, "old_app", "new_app")
    # Assert
    assert expected in result.error


def test_merge_drops_the_second_of_two_equal_files(two_apps):
    # Arrange
    (two_apps / "old_app" / "data.db").unlink()
    # Act
    _apply(two_apps, "old_app", "new_app")
    # Assert
    assert _snapshot(two_apps) == {
        "new_app/__init__.py": "",
        "new_app/data.db": "the live data\n",
    }


def test_merge_does_not_reach_through_a_link(tmp_path):
    # Arrange
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    (root / "old_app" / "data").mkdir(parents=True)
    (root / "old_app" / "data" / "x.txt").write_text("x\n")
    (root / "new_app").mkdir()
    (root / "new_app" / "data").symlink_to(outside)
    # Act
    _apply(root, "old_app", "new_app")
    # Assert
    assert list(outside.iterdir()) == []


def test_files_of_two_renamed_directories_may_not_meet(tmp_path):
    # Arrange
    for number in (1, 2):
        (tmp_path / f"run_v{number}").mkdir()
        (tmp_path / f"run_v{number}" / "r.csv").write_text(f"{number}\n")
    before = _snapshot(tmp_path)
    # Act
    _apply(tmp_path, r"_v\d", "", regex=True)
    # Assert
    assert _snapshot(tmp_path) == before


def test_skipped_items_no_longer_collide(three_plots):
    # Arrange
    keep = ["f-001", "f-002"]
    # Act
    _apply(three_plots, r"_v\d", "", regex=True, skip_ids=keep)
    # Assert
    assert sorted(_snapshot(three_plots)) == ["plot.py", "plot_v2.py", "plot_v3.py"]


@pytest.fixture
def linked(tmp_path):
    """root/ with a directory that is renamed; outside/ has the same name in it."""
    outside = tmp_path / "outside" / "old_data"
    outside.mkdir(parents=True)
    (outside / "x.txt").write_text("outside\n")
    root = tmp_path / "root"
    (root / "old_data").mkdir(parents=True)
    (root / "old_data" / "x.txt").write_text("inside\n")
    return root


@pytest.mark.parametrize("absolute", [True, False])
def test_link_to_a_place_outside_still_works(linked, absolute):
    # Arrange
    target = linked.parent / "outside" / "old_data" / "x.txt"
    link = linked / "link"
    link.symlink_to(target if absolute else os.path.relpath(target, linked))
    # Act
    _apply(linked, "old_data", "new_data")
    # Assert
    assert link.read_text() == "outside\n"


def test_link_to_a_place_outside_is_reported(linked):
    # Arrange
    link = linked / "link"
    link.symlink_to(linked.parent / "outside" / "old_data")
    # Act
    result = preview_rename("old_data", "new_data", directory=str(linked))
    # Assert
    assert {"path": str(link), "reason": "link_outside"} in result.skipped


@pytest.mark.parametrize("absolute", [True, False])
def test_link_inside_follows_the_renamed_directory(linked, absolute):
    # Arrange
    target = linked / "old_data" / "x.txt"
    link = linked / "link"
    link.symlink_to(target if absolute else "old_data/x.txt")
    # Act
    _apply(linked, "old_data", "new_data")
    # Assert
    assert link.read_text() == "inside\n"


def test_absolute_link_keeps_the_name_of_the_root(tmp_path):
    # Arrange
    root = tmp_path / "old_project"
    (root / "old_data").mkdir(parents=True)
    (root / "old_data" / "x.txt").write_text("inside\n")
    (root / "link").symlink_to(root / "old_data" / "x.txt")
    # Act
    _apply(root, "old_", "new_")
    # Assert
    assert (root / "link").read_text() == "inside\n"


def test_link_to_an_excluded_directory_stays(tmp_path):
    # Arrange
    kept = tmp_path / "node_modules" / "old_data"
    kept.mkdir(parents=True)
    (kept / "x.txt").write_text("kept\n")
    (tmp_path / "link").symlink_to("node_modules/old_data/x.txt")
    # Act
    _apply(tmp_path, "old_data", "new_data")
    # Assert
    assert (tmp_path / "link").read_text() == "kept\n"


def test_plan_changes_nothing_on_disk(two_apps):
    # Arrange
    before = _snapshot(two_apps)
    config = RenameConfig("old_app", "new_app", directory=str(two_apps))
    # Act
    plan_rename(config, str(two_apps))
    # Assert
    assert _snapshot(two_apps) == before


@pytest.fixture
def broken_repo(tmp_path):
    """A git repository with unsaved work and an index git cannot read."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.txt").write_text("old_name unsaved\n")
    (tmp_path / ".git" / "index").write_bytes(b"not an index")
    return tmp_path


def test_git_that_fails_stops_the_rename(broken_repo):
    # Arrange
    target = broken_repo / "a.txt"
    # Act
    execute_rename("old_name", "new_name", directory=str(broken_repo))
    # Assert
    assert target.read_text() == "old_name unsaved\n"


def test_git_that_fails_is_named_in_the_error(broken_repo):
    # Arrange
    expected = "Cannot tell whether there are uncommitted changes"
    # Act
    result = execute_rename("old_name", "new_name", directory=str(broken_repo))
    # Assert
    assert result.error.startswith(expected)
