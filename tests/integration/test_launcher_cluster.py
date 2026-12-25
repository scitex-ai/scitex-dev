"""Only the cluster of the CI launcher is declared disposable by conftest."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from tests._launcher_cluster import launcher_cluster_dsn


def _environ(scratch: Path) -> dict[str, str]:
    """What the launcher passes for a running cluster below ``scratch``."""
    data = scratch / "postgres" / "data"
    data.mkdir(parents=True)
    (data / "postmaster.pid").write_text("1\n")
    sockets = quote(str(scratch / "postgres"), safe="")
    return {
        "TMPDIR": str(scratch),
        "SCITEX_STORE_DSN": f"postgresql://postgres@{sockets}/postgres",
    }


@pytest.fixture
def launched(tmp_path):
    return _environ(tmp_path / "ci-scitex_dev-1-1-3.12")


def test_the_launchers_cluster_is_recognised(launched):
    # Arrange
    expected = launched["SCITEX_STORE_DSN"]
    # Act
    declared = launcher_cluster_dsn(launched)
    # Assert
    assert declared == expected


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://u@db.example.org:55432/scitex",
        "postgresql://ci@127.0.0.1:5432/ci",
        "postgresql://postgres@%2Fhome%2Fu%2Frun/postgres",
        "",
    ],
)
def test_another_store_is_not_declared_also_on_a_ci_runner(launched, dsn):
    # Arrange
    environ = {**launched, "SCITEX_STORE_DSN": dsn, "GITHUB_ACTIONS": "true"}
    # Act
    declared = launcher_cluster_dsn(environ)
    # Assert
    assert declared is None


def test_a_cluster_that_does_not_run_is_not_declared(launched):
    # Arrange
    Path(launched["TMPDIR"], "postgres", "data", "postmaster.pid").unlink()
    # Act
    declared = launcher_cluster_dsn(launched)
    # Assert
    assert declared is None


def test_a_scratch_directory_of_something_else_is_no_mark(tmp_path):
    # Arrange
    environ = _environ(tmp_path / "somebody-elses-scratch")
    # Act
    declared = launcher_cluster_dsn(environ)
    # Assert
    assert declared is None


# EOF
