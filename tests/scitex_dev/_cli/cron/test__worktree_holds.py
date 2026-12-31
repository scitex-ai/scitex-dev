"""worktree-gc on real repositories: what it must not take along."""

import io
import os
import subprocess
import time
from pathlib import Path

import pytest

from scitex_dev._cli.cron import _worktree_gc

DAY = 86400


def _git(folder, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@t.invalid"]
    subprocess.run(
        ["git", "-C", str(folder), *who, *args], check=True, capture_output=True
    )


def _make_old(folder, days=10):
    """Set every time below ``folder`` back, the top folder last."""
    then = time.time() - days * DAY
    for dirpath, dirnames, filenames in os.walk(folder, topdown=False):
        for name in (*filenames, *dirnames):
            os.utime(os.path.join(dirpath, name), (then, then), follow_symlinks=False)
    os.utime(folder, (then, then))


@pytest.fixture
def worktree(tmp_path):
    """An abandoned agent worktree, ten days old, with nothing to lose."""
    repo = tmp_path / "repo"
    (repo / "results").mkdir(parents=True)
    (repo / "results" / "kept.txt").write_text("tracked\n")
    (repo / ".gitignore").write_text("*.csv\n__pycache__/\n")
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "start")
    path = repo / ".claude" / "worktrees" / "agent-1"
    _git(repo, "worktree", "add", "-q", "-b", "agent-1", str(path))
    _make_old(path)
    return path


def _run(worktree, **options):
    root = worktree.parents[2]
    out = io.StringIO()
    result = _worktree_gc.run_once(
        roots=[str(root)], max_age_days=3, out=out, **options
    )
    return result.per_worktree[0]


def test_an_abandoned_worktree_is_removed(worktree):
    # Arrange
    # Act
    _run(worktree)
    # Assert
    assert not worktree.exists()


def test_a_file_written_deep_inside_keeps_it(worktree):
    # Arrange
    folder = worktree / "results"
    before = folder.stat().st_mtime
    (folder / "kept.txt").write_text("tracked\n")
    os.utime(folder, (before, before))
    # Act
    outcome = _run(worktree)
    # Assert
    assert outcome.action == "skipped-fresh"


def test_old_ignored_results_keep_it(worktree):
    # Arrange
    (worktree / "results" / "now.csv").write_text("1,2\n")
    _make_old(worktree)
    # Act
    _run(worktree)
    # Assert
    assert (worktree / "results" / "now.csv").read_text() == "1,2\n"


def test_the_kept_file_is_named(worktree):
    # Arrange
    (worktree / "results" / "now.csv").write_text("1,2\n")
    _make_old(worktree)
    # Act
    outcome = _run(worktree)
    # Assert
    assert "results/now.csv" in outcome.detail


def test_a_plain_cache_does_not_keep_it(worktree):
    # Arrange
    (worktree / "__pycache__").mkdir()
    (worktree / "__pycache__" / "x.pyc").write_bytes(b"x")
    _make_old(worktree)
    # Act
    _run(worktree)
    # Assert
    assert not worktree.exists()


def test_a_commit_on_no_branch_keeps_it(worktree):
    # Arrange
    _git(worktree, "checkout", "-q", "--detach")
    (worktree / "work.py").write_text("x = 1\n")
    _git(worktree, "add", ".")
    _git(worktree, "commit", "-q", "-m", "only here")
    _make_old(worktree)
    # Act
    outcome = _run(worktree)
    # Assert
    assert "is on no branch" in outcome.detail


def test_the_dry_run_gives_the_same_answer(worktree):
    # Arrange
    (worktree / "results" / "now.csv").write_text("1,2\n")
    _make_old(worktree)
    # Act
    outcome = _run(worktree, dry_run=True)
    # Assert
    assert outcome.action == "skipped-refused"


def test_a_worktree_git_cannot_read_is_kept(worktree):
    # Arrange
    index = worktree.parents[2] / ".git" / "worktrees" / "agent-1" / "index"
    Path(index).write_bytes(b"not an index")
    # Act
    _run(worktree)
    # Assert
    assert worktree.exists()
