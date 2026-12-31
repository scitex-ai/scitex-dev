#!/usr/bin/env python3
"""Which Python, which source and which time limit the pre-push gate uses.

Each test pushes nothing: it runs the shipped ``pre-push.sh`` (or
``run_testmon.sh``) as a real process in a throwaway repository. Only the
programs around the script (``scitex-dev``, the interpreter) are small
executables written by the test.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scitex_dev._hooks import pre_push_sh_path, run_testmon_sh_path
from tests._child_env import with_loader_path

_TOOLS = [
    *("bash", "basename", "cat", "cp", "dirname", "env", "git", "mkdir"),
    *("mktemp", "rm"),
    *("readlink", "sh", "sleep", "timeout", "tr", "wc"),
]


def _executable(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        timeout=60,
    )


@pytest.fixture
def gate(tmp_path):
    """A repository with one new module to push, and a bare PATH."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--initial-branch=main")
    _git(repo, "commit", "--allow-empty", "-m", "base")
    _git(repo, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
    module = repo / "src" / "gate_demo_pkg" / "__init__.py"
    module.parent.mkdir(parents=True)
    module.write_text("PUSHED = True\n", encoding="utf-8")
    _git(repo, "add", "src")
    _git(repo, "commit", "-m", "module")

    path = tmp_path / "bin"
    path.mkdir()
    for name in _TOOLS:
        real = subprocess.run(
            ["bash", "-c", f"command -v {name}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        (path / name).symlink_to(real)
    _executable(path / "python3", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    _executable(
        path / "scitex-dev",
        "#!/bin/sh\n"
        f'[ "$1 $2" = "hooks show-path" ] && echo "{tmp_path}/tests.sh"\n'
        "exit 0\n",
    )

    def run(**extra: str) -> subprocess.CompletedProcess:
        env = with_loader_path(
            {"PATH": str(path), "HOME": str(tmp_path), "LC_ALL": "C", **extra}
        )
        return subprocess.run(
            ["bash", pre_push_sh_path()],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            cwd=str(repo),
            env=env,
        )

    run.repo = repo
    run.tests_step = lambda body: (
        (repo / "tests").mkdir(),
        _executable(tmp_path / "tests.sh", "#!/bin/sh\n" + body),
    )
    return run


def _logging_python(log: Path) -> str:
    """An interpreter that notes its use, then does the real work."""
    return f'#!/bin/sh\necho used >> "{log}"\nexec "{sys.executable}" "$@"\n'


class TestImportCheck:
    def test_module_of_the_pushed_tree_is_importable(self, gate):
        # Arrange
        expected = "import-smoke clean"
        # Act
        proc = gate()
        # Assert
        assert expected in proc.stderr, proc.stderr

    def test_pushed_tree_wins_over_another_installed_checkout(self, gate, tmp_path):
        # Arrange
        other = tmp_path / "other" / "gate_demo_pkg"
        other.mkdir(parents=True)
        (other / "__init__.py").write_text("", encoding="utf-8")
        module = gate.repo / "src" / "gate_demo_pkg" / "__init__.py"
        module.write_text("raise RuntimeError('broken push')\n", encoding="utf-8")
        _git(gate.repo, "commit", "-am", "broken")
        # Act
        proc = gate(PYTHONPATH=str(other.parent))
        # Assert
        assert "broken push" in proc.stderr, proc.stderr

    def test_uncommitted_fix_does_not_hide_a_broken_commit(self, gate):
        # Arrange
        module = gate.repo / "src" / "gate_demo_pkg" / "__init__.py"
        module.write_text("raise RuntimeError('broken push')\n", encoding="utf-8")
        _git(gate.repo, "commit", "-am", "broken")
        module.write_text("PUSHED = True\n", encoding="utf-8")
        # Act
        proc = gate()
        # Assert
        assert "broken push" in proc.stderr, proc.stderr

    def test_module_that_was_not_committed_is_missed(self, gate):
        # Arrange
        package = gate.repo / "src" / "gate_demo_pkg"
        (package / "__init__.py").write_text("from . import new\n", encoding="utf-8")
        _git(gate.repo, "commit", "-am", "uses new")
        (package / "new.py").write_text("", encoding="utf-8")
        # Act
        proc = gate()
        # Assert
        assert "IMPORT FAIL: gate_demo_pkg" in proc.stderr, proc.stderr

    def test_uncommitted_mistake_does_not_stop_a_good_commit(self, gate):
        # Arrange
        module = gate.repo / "src" / "gate_demo_pkg" / "__init__.py"
        module.write_text("raise RuntimeError('unfinished')\n", encoding="utf-8")
        # Act
        proc = gate()
        # Assert
        assert "import-smoke clean" in proc.stderr, proc.stderr

    def test_python_of_the_repository_is_preferred(self, gate, tmp_path):
        # Arrange
        log = tmp_path / "venv.log"
        _executable(gate.repo / ".venv" / "bin" / "python", _logging_python(log))
        # Act
        gate()
        # Assert
        assert log.exists()

    def test_named_python_wins_over_the_one_of_the_repository(self, gate, tmp_path):
        # Arrange
        log = tmp_path / "venv.log"
        _executable(gate.repo / ".venv" / "bin" / "python", _logging_python(log))
        named = _executable(tmp_path / "named", _logging_python(tmp_path / "named.log"))
        # Act
        gate(SCITEX_DEV_PYTHON=str(named))
        # Assert
        assert not log.exists()


class TestTestStep:
    def test_slow_tests_do_not_fall_under_the_short_limit(self, gate):
        # Arrange
        gate.tests_step("sleep 6\nexit 0\n")
        # Act
        proc = gate(SCITEX_DEV_PREPUSH_TIMEOUT="5")
        # Assert
        assert "scope tests clean" in proc.stderr, proc.stderr

    def test_own_limit_still_stops_a_hanging_test(self, gate):
        # Arrange
        gate.tests_step("sleep 60\n")
        # Act
        proc = gate(SCITEX_DEV_PREPUSH_SCOPE_TIMEOUT="1")
        # Assert
        assert "scope tests returned 124" in proc.stderr, proc.stderr

    def test_repository_python_without_testmon_is_not_forced_on_the_tests(self, gate):
        # Arrange
        _executable(gate.repo / ".venv" / "bin" / "python", "#!/bin/sh\nexit 1\n")
        gate.tests_step('echo "tests use: [$SCITEX_DEV_PYTHON]"\n')
        # Act
        proc = gate()
        # Assert
        assert "tests use: []" in proc.stderr, proc.stderr


#: Answers like pytest: --testmon crashes inside the tool (code 3), a run
#: without it ends with the code in $PLAIN.
_CRASHING_TESTMON = """#!/bin/sh
case "$1" in -c) exec "{python}" "$@";; esac
case " $* " in *" --testmon "*) exit 3;; esac
echo "plain run: $*"
exit "$PLAIN"
"""


@pytest.mark.parametrize("plain", [0, 1])
def test_crash_of_testmon_runs_the_same_tests_without_it(gate, tmp_path, plain):
    # Arrange
    python = _executable(
        tmp_path / "py", _CRASHING_TESTMON.format(python=sys.executable)
    )
    env = with_loader_path(
        {
            "PATH": str(tmp_path / "bin"),
            "HOME": str(tmp_path),
            "SCITEX_TESTMON_CACHE_ROOT": str(tmp_path / "cache"),
            "SCITEX_DEV_PYTHON": str(python),
            "PLAIN": str(plain),
        }
    )
    # Act
    proc = subprocess.run(
        ["bash", run_testmon_sh_path(), "-x", "tests"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        cwd=str(gate.repo),
        env=env,
    )
    # Assert
    assert (proc.returncode, "plain run: -m pytest -x tests" in proc.stdout) == (
        plain,
        True,
    ), proc.stderr


# EOF


class TestWhichFilesAreLookedAt:
    """The gate names how many files it compares; 0 would look like a pass."""

    def test_the_new_module_is_counted(self, gate):
        # Arrange
        expected = "1 changed .py file(s) (range=origin/HEAD...HEAD)"
        # Act
        proc = gate()
        # Assert
        assert expected in proc.stderr, proc.stderr

    def test_develop_is_used_when_origin_has_no_head(self, gate):
        # Arrange
        _git(gate.repo, "update-ref", "refs/remotes/origin/develop", "HEAD~1")
        _git(gate.repo, "update-ref", "-d", "refs/remotes/origin/HEAD")
        # Act
        proc = gate()
        # Assert
        assert "1 changed .py file(s) (range=origin/develop...HEAD)" in proc.stderr

    def test_every_file_counts_when_origin_has_nothing(self, gate):
        # Arrange
        _git(gate.repo, "update-ref", "-d", "refs/remotes/origin/HEAD")
        # Act
        proc = gate()
        # Assert
        assert "1 changed .py file(s) (range=all tracked files)" in proc.stderr

    def test_a_renamed_and_changed_file_is_counted(self, gate):
        # Arrange
        package = gate.repo / "src" / "gate_demo_pkg"
        (package / "old.py").write_text("A = 1\nB = 2\nC = 3\nD = 4\n")
        _git(gate.repo, "add", "src")
        _git(gate.repo, "commit", "-m", "old")
        _git(gate.repo, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
        _git(gate.repo, "mv", "src/gate_demo_pkg/old.py", "src/gate_demo_pkg/new.py")
        (package / "new.py").write_text("A = 1\nB = 2\nC = 3\nD = 5\n")
        _git(gate.repo, "commit", "-am", "new")
        # Act
        proc = gate()
        # Assert
        assert "1 changed .py file(s)" in proc.stderr, proc.stderr
