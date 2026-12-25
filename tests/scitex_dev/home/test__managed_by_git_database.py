#!/usr/bin/env python3
"""The journal of a database stays beside the database (real SQLite, real git)."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest
from scitex_dev.home import ensure_dotscitex_managed_by_git

READ = "import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute('select x from t').fetchall())"


@pytest.fixture
def adopted(tmp_path):
    """A home whose database has a row that is still only in the journal."""
    folder = tmp_path / ".scitex" / "pkg"
    folder.mkdir(parents=True)
    path = folder / "s.db"
    writer = sqlite3.connect(path)
    writer.execute("pragma journal_mode=wal")
    writer.execute("create table t(x)")
    writer.commit()
    writer.execute("pragma wal_checkpoint(truncate)")
    writer.execute("insert into t values('saved row')")
    writer.commit()
    out = ensure_dotscitex_managed_by_git(tmp_path)
    yield SimpleNamespace(out=out, path=path)
    writer.close()


def test_another_program_still_reads_the_saved_row(adopted):
    # Arrange
    command = [sys.executable, "-c", READ, str(adopted.path)]
    # Act
    done = subprocess.run(command, capture_output=True, text=True)
    # Assert
    assert done.stdout.strip() == "[('saved row',)]"


def test_journal_is_still_a_file_beside_the_database(adopted):
    # Arrange
    journal = adopted.path.with_name("s.db-wal")
    # Act
    is_link = journal.is_symlink()
    # Assert
    assert is_link is False


def test_kept_journals_are_reported(adopted):
    # Arrange
    expected = ["pkg/s.db-shm", "pkg/s.db-wal"]
    # Act
    kept = adopted.out.get("database_journals_kept")
    # Assert
    assert kept == expected


# EOF
