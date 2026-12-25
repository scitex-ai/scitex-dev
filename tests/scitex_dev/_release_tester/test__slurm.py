"""Only the old runs of the command itself are deleted, whatever else is in the folder."""

from __future__ import annotations

from datetime import datetime, timezone

from scitex_dev._release_tester._slurm import delete_old_results, new_run_folder

NOW = datetime(2026, 12, 31, tzinfo=timezone.utc)
OLD = datetime(2026, 11, 30, 19, 40, tzinfo=timezone.utc)


def test_only_runs_older_than_30_days_are_deleted(tmp_path):
    # Arrange
    new_run_folder(tmp_path, OLD, "test-releases")
    new_run_folder(tmp_path, OLD.replace(month=12, day=2), "test-releases")
    (tmp_path / "notes").mkdir()
    # Act
    delete_old_results(tmp_path, NOW, "test-releases")
    # Assert
    assert sorted(p.name for p in tmp_path.iterdir()) == ["20261202T194000Z", "notes"]


def test_the_names_of_deleted_runs_are_returned(tmp_path):
    # Arrange
    new_run_folder(tmp_path, OLD, "test-releases")
    # Act
    deleted = delete_old_results(tmp_path, NOW, "test-releases")
    # Assert
    assert deleted == ["20261130T194000Z"]


def test_an_old_folder_without_a_mark_is_kept(tmp_path):
    # Arrange
    folder = tmp_path / "20260101T000000Z"
    folder.mkdir()
    # Act
    delete_old_results(tmp_path, NOW, "test-releases")
    # Assert
    assert folder.is_dir()


def test_an_old_run_of_another_command_is_kept(tmp_path):
    # Arrange
    folder = new_run_folder(tmp_path, OLD, "validate-skills-drift")
    # Act
    delete_old_results(tmp_path, NOW, "test-releases")
    # Assert
    assert folder.is_dir()


def test_one_line_tells_of_all_kept_folders_without_a_mark(tmp_path, capfd):
    # Arrange
    for name in ("20260101T000000Z", "20260102T000000Z"):
        (tmp_path / name).mkdir()
    # Act
    delete_old_results(tmp_path, NOW, "test-releases")
    shown = "".join(capfd.readouterr())
    # Assert
    assert (shown.count("\n"), "2 old folder(s)" in shown) == (1, True), shown
