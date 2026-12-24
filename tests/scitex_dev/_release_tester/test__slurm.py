"""Results of 30 days are kept, and nothing else in the folder is touched."""

from __future__ import annotations

from datetime import datetime, timezone

from scitex_dev._release_tester._slurm import delete_old_results

NOW = datetime(2026, 12, 31, tzinfo=timezone.utc)


def test_only_runs_older_than_30_days_are_deleted(tmp_path):
    # Arrange
    kept = ["20261202T194000Z", "20261230T194000Z", "notes", "20200101"]
    for name in ("20261130T194000Z", *kept):
        (tmp_path / name).mkdir()
    # Act
    delete_old_results(tmp_path, NOW)
    # Assert
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(kept)


def test_the_names_of_deleted_runs_are_returned(tmp_path):
    # Arrange
    (tmp_path / "20261130T194000Z").mkdir()
    # Act
    deleted = delete_old_results(tmp_path, NOW)
    # Assert
    assert deleted == ["20261130T194000Z"]
