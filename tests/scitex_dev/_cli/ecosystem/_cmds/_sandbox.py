"""A made-up ecosystem of real git repositories, for the CLI tests.

Nothing here reaches a network: ``origin`` is a bare repository in the
temporary folder, and git may use local paths only.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

from click.testing import CliRunner

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    # A clone from a hosting service fails at once.
    "GIT_ALLOW_PROTOCOL": "file",
}


@contextmanager
def environment(**values: str):
    """Set real environment variables, and put the old ones back."""
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, old in saved.items():
            os.environ.pop(key, None)
            os.environ.update({} if old is None else {key: old})


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ENV},
    )
    return done.stdout.strip()


def commit(repo: Path, name: str) -> str:
    """Commit a new file; the id of the commit."""
    (repo / name).write_text(name + "\n")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)
    return git(repo, "rev-parse", "HEAD")


def make_repo(folder: Path) -> tuple[Path, Path]:
    """``(origin, work)``: a bare origin and a checkout on ``develop``."""
    origin = folder / "origin.git"
    work = folder / "pkg-a"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    git(work, "checkout", "-q", "-b", "develop")
    git(work, "remote", "add", "origin", str(origin))
    commit(work, "README.md")
    git(work, "push", "-q", "-u", "origin", "develop")
    return origin, work


def program(folder: Path, name: str, script: str) -> dict[str, str]:
    """A program ``name`` that runs ``script``; the environment that finds it."""
    bin_dir = folder / "bin"
    bin_dir.mkdir()
    file = bin_dir / name
    file.write_text("#!/bin/bash\n" + script)
    file.chmod(0o755)
    return {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}


def invoke(repo: Path, *argv: str, **env: str):
    """Run ``scitex-dev ecosystem ARGV`` on an ecosystem of one: ``pkg-a``."""
    from scitex_dev._cli import main
    from scitex_dev._ecosystem._core import ECOSYSTEM

    saved = dict(ECOSYSTEM)
    ECOSYSTEM.clear()
    ECOSYSTEM["pkg-a"] = {
        "local_path": str(repo),
        "github_repo": "example/pkg-a",
        "pypi_name": "pkg-a",
        "import_name": "pkg_a",
        "category": "library",
    }
    try:
        with environment(**{**GIT_ENV, **env}):
            return CliRunner().invoke(main, ["ecosystem", *argv])
    finally:
        ECOSYSTEM.clear()
        ECOSYSTEM.update(saved)
