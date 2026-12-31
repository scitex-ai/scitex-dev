"""The actual backend must ship the source-owned CLI dictionary."""

import subprocess
import sys
import tarfile
from pathlib import Path


def test_backend_copies_the_canonical_dictionary_to_the_installable_package(tmp_path):
    # Arrange
    root = Path(__file__).resolve().parents[2]
    target = tmp_path / "build" / "scitex_dev" / "_cli_audit_dict.yaml"
    canonical = root / ".scitex" / "dev" / "cli-audit-dict.yaml"
    # Act
    built = subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools import setup; setup()",
            "egg_info",
            "--egg-base",
            str(tmp_path),
            "build_py",
            "--build-lib",
            str(tmp_path / "build"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    # Assert
    assert (built.returncode, target.read_bytes() if target.exists() else None) == (
        0,
        canonical.read_bytes(),
    )


def test_editable_backend_builds_without_a_preexisting_package_directory(tmp_path):
    # Arrange
    root = Path(__file__).resolve().parents[2]
    # Act
    built = subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools import setup; setup()",
            "egg_info",
            "--egg-base",
            str(tmp_path),
            "editable_wheel",
            "--dist-dir",
            str(tmp_path / "dist"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    # Assert
    assert (built.returncode, len(list((tmp_path / "dist").glob("*.whl")))) == (
        0,
        1,
    ), built.stdout + built.stderr


def test_backend_ships_every_tracked_package_file_without_git_metadata(tmp_path):
    # Arrange
    root = Path(__file__).resolve().parents[2]
    build = tmp_path / "build"
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", "src/scitex_dev"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.split("\0")
    # Recorded arrays from a decorator run; no code reads them.
    unshipped = "src/scitex_dev/_core/decorators_out/"
    expected = {
        name.removeprefix("src/")
        for name in tracked
        if name and not name.startswith(unshipped)
    }
    # Act
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools import setup; setup()",
            "egg_info",
            "--egg-base",
            str(tmp_path),
            "build_py",
            "--build-lib",
            str(build),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    shipped = {
        path.relative_to(build).as_posix()
        for path in build.rglob("*")
        if path.is_file()
    }
    # Assert
    assert len(expected) > 100 and expected - shipped == set()


def test_source_distribution_carries_the_canonical_dictionary(tmp_path):
    # Arrange
    root = Path(__file__).resolve().parents[2]
    # Act
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from setuptools import setup; setup()",
            "egg_info",
            "--egg-base",
            str(tmp_path),
            "sdist",
            "--dist-dir",
            str(tmp_path / "dist"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    (archive,) = (tmp_path / "dist").glob("*.tar.gz")
    with tarfile.open(archive) as opened:
        names = {name.partition("/")[2] for name in opened.getnames()}
    # Assert
    assert ".scitex/dev/cli-audit-dict.yaml" in names
