"""``ecosystem clean-root``: a preview moves nothing (real git repository)."""

from __future__ import annotations

from ._sandbox import invoke, make_repo


def _repo_with_results(tmp_path):
    _origin, work = make_repo(tmp_path)
    (work / "my_results").mkdir()
    (work / "my_results" / "run.csv").write_text("9\n")
    return work


def test_dry_run_with_yes_leaves_the_folder_in_place(tmp_path):
    # Arrange
    work = _repo_with_results(tmp_path)
    # Act
    invoke(work, "clean-root", "pkg-a", "--dry-run", "--yes")
    # Assert
    assert (work / "my_results" / "run.csv").is_file()


def test_yes_alone_moves_the_folder(tmp_path):
    # Arrange
    work = _repo_with_results(tmp_path)
    # Act
    invoke(work, "clean-root", "pkg-a", "--yes")
    # Assert
    assert not (work / "my_results").exists()
