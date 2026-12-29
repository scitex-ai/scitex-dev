"""The shared guard keeps tests on this machine and away from the caller's keys.

The guard changes a whole process and cannot be taken back, so every test starts an
interpreter of its own. The "real" remote programs there are stand-ins that write down
that they ran; `reached` holds what they wrote. No real one is called, and every other
address belongs to no machine: `.invalid` (RFC 2606) and 192.0.2.0/24 (RFC 5737).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SRC = Path(__file__).resolve().parents[3] / "src"
KEY_NAMES = ("SSH_AUTH_SOCK", "GITHUB_TOKEN", "EXAMPLE_API_KEY", "AWS_PROFILE")
NEEDS_RSYNC = pytest.mark.skipif(shutil.which("rsync") is None, reason="no rsync here")

_START = """\
import os, socket, subprocess, sys
from pathlib import Path
from scitex_dev.testing.isolation import isolate_tests

REAL = os.environ["REAL"]
isolate_tests({{}}, {options})
CALLS = Path(os.environ["HOME"]).parent / "calls"


def error_of(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except Exception as error:
        return type(error).__name__


"""


def _program(folder: Path, name: str, text: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(f"#!/bin/sh\n{text}\n")
    (folder / name).chmod(0o755)


@pytest.fixture
def guarded(tmp_path):
    """Run code in an interpreter of its own that has called `isolate_tests`."""
    real, reached = tmp_path / "real", tmp_path / "reached"
    for name in ("ssh", "nc", "docker", "launch"):
        _program(real, name, f'echo "${{0##*/}} $*" >> "{reached}"')

    def run(code, options="", **env):
        done = subprocess.run(
            [sys.executable, "-c", _START.format(options=options) + code],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "PYTHONPATH": str(SRC),
                "PATH": f"{real}{os.pathsep}{os.environ['PATH']}",
                "REAL": str(real),
                **env,
            },
        )
        return SimpleNamespace(
            out=done.stdout.strip() or done.stderr[-600:],
            reached=reached.read_text() if reached.exists() else "",
            real=real,
        )

    return run


@pytest.fixture
def package(tmp_path):
    """Run pytest on a small package whose conftest makes the documented call."""
    folder = tmp_path / "package" / "tests"
    folder.mkdir(parents=True)

    def run(test, conftest=None, python_path=SRC, **env):
        (folder / "conftest.py").write_text(
            conftest
            or "from scitex_dev.testing.isolation import isolate_tests\n\n"
            "isolate_tests(globals())\n"
        )
        (folder / "test_it.py").write_text(test)
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", folder],
            capture_output=True,
            text=True,
            cwd=folder.parent,
            env={**os.environ, "PYTHONPATH": str(python_path), **env},
        )

    return run


# --- programs ----------------------------------------------------------------


@pytest.mark.parametrize(
    "program",
    "ssh scp sftp curl gh sbatch qsub nc ncat rclone docker podman kubectl aws "
    "gcloud".split(),
)
def test_a_remote_program_is_a_stand_in_that_notes_and_refuses(program, guarded):
    # Arrange
    code = (
        f"done = subprocess.run(['sh', '-c', '{program} nowhere.invalid'])\n"
        "print(done.returncode, CALLS.read_text())"
    )
    # Act
    child = guarded(code)
    # Assert
    assert (child.out, child.reached) == (f"255 {program} nowhere.invalid", "")


DATABASE_PROGRAMS = (
    "psql pg_dump pg_restore pg_basebackup pg_isready createdb dropdb redis-cli "
    "telnet socat ftp"
).split()
LIBPQ_NAMES = (
    "PGHOST PGHOSTADDR PGPORT PGUSER PGDATABASE PGSERVICE PGSERVICEFILE "
    "PGSYSCONFDIR PGPASSWORD PGPASSFILE"
).split()


@pytest.mark.parametrize("program", DATABASE_PROGRAMS)
def test_a_database_or_relay_program_is_refused(program, guarded):
    # Arrange
    code = (
        f"done = subprocess.run(['sh', '-c', '{program} nowhere.invalid'])\n"
        "print(done.returncode, CALLS.read_text())"
    )
    # Act
    child = guarded(code)
    # Assert
    assert child.out == f"255 {program} nowhere.invalid"


@pytest.mark.parametrize("name", LIBPQ_NAMES)
def test_a_libpq_setting_of_the_caller_is_gone(name, guarded):
    # Arrange
    code = f"print('{name}' in os.environ)"
    # Act
    child = guarded(code, **{name: "192.0.2.1"})
    # Assert
    assert child.out == "False"


def test_a_libpq_setting_that_is_kept_stays(guarded):
    # Arrange
    code = "print(os.environ.get('PGHOST'))"
    # Act
    child = guarded(code, options="keep=['PGHOST']", PGHOST="192.0.2.1")
    # Assert
    assert child.out == "192.0.2.1"


# Every way to start a listed program by its full path, or on a PATH of the test.
_WAYS = {
    "popen": "subprocess.run, [REAL + '/ssh', 'x']",
    "popen-executable": "subprocess.run, ['harmless'], executable=REAL + '/ssh'",
    "popen-path-of-the-test": "subprocess.run, ['ssh', 'x'], env={'PATH': REAL}",
    "popen-shell": "subprocess.run, REAL + '/ssh x', shell=True",
    "sh-c": "subprocess.run, ['sh', '-c', 'cd / && ' + REAL + '/ssh x']",
    "sh-c-quoted": "subprocess.run, ['/bin/sh', '-c', 'P=\"' + REAL + '/ssh\"; $P x']",
    "sh-c-path-of-the-test": "subprocess.run, ['/bin/sh', '-c', 'ssh x'], "
    "env={'PATH': REAL}",
    "env": "subprocess.run, ['env', 'A=1', REAL + '/ssh', 'x']",
    "timeout-sh-c": "subprocess.run, ['timeout', '9', 'sh', '-c', REAL + '/ssh x']",
    "os.system": "os.system, REAL + '/ssh x'",
    "os.execv": "os.execv, REAL + '/ssh', ['ssh', 'x']",
    "os.execve": "os.execve, REAL + '/ssh', ['ssh', 'x'], {}",
    "os.execvpe": "os.execvpe, 'ssh', ['ssh', 'x'], {'PATH': REAL}",
    "os.execv-sh": "os.execv, '/bin/sh', ['sh', '-c', REAL + '/ssh x']",
    "os.posix_spawn": "os.posix_spawn, REAL + '/ssh', ['ssh', 'x'], {}",
    "os.posix_spawn-sh": "os.posix_spawn, '/bin/sh', ['sh', '-c', REAL + '/ssh x'], {}",
}


@pytest.mark.parametrize("way", _WAYS.values(), ids=_WAYS)
def test_the_real_program_is_refused_however_it_is_started(way, guarded):
    # Arrange
    code = f"print(error_of({way}), str(CALLS.exists()), flush=True)"
    # Act
    child = guarded(code)
    # Assert
    assert (child.out, child.reached) == ("PermissionError True", "")


def test_the_real_program_is_refused_when_a_forked_child_starts_it(guarded):
    # Arrange
    code = "print(os.spawnv(os.P_WAIT, REAL + '/ssh', ['ssh']), CALLS.read_text())"
    # Act
    child = guarded(code)
    # Assert
    assert (child.out, child.reached) == (f"127 os.exec {child.real}/ssh", "")


@pytest.mark.parametrize(
    "way",
    [
        "subprocess.run, ['sh', '-c', 'echo ssh docker']",
        "subprocess.run, ['ls', REAL + '/ssh']",
        "os.system, 'true'",
        "subprocess.run, [sys.executable, '-c', '']",
    ],
)
def test_other_programs_run(way, guarded):
    # Arrange
    code = f"error = error_of({way})\nprint(error, CALLS.exists())"
    # Act
    child = guarded(code)
    # Assert
    assert child.out.splitlines()[-1] == "None False"


def test_a_file_that_serves_many_names_is_refused_only_under_the_listed_one(
    guarded, tmp_path
):
    # Arrange: as where one binary is the shell and the download program
    many = tmp_path / "many"
    _program(many, "multi", "exit 0")
    (many / "wget").symlink_to("multi")
    (many / "list").symlink_to("multi")
    code = "print(*(error_of(subprocess.run, [REAL + n]) for n in ('/wget', '/list')))"
    # Act
    child = guarded(code, REAL=str(many), PATH=f"{many}:{os.environ['PATH']}")
    # Assert
    assert child.out == "PermissionError None"


def test_a_stand_in_of_the_test_is_used(guarded):
    # Arrange
    code = (
        "own = Path(os.environ['HOME']) / 'ssh'\n"
        "own.write_text('#!/bin/sh\\necho answer\\n')\n"
        "own.chmod(0o755)\n"
        "os.environ['PATH'] = f\"{own.parent}:{os.environ['PATH']}\"\n"
        "print(subprocess.check_output(['ssh', 'x'], text=True), CALLS.exists())"
    )
    # Act
    child = guarded(code)
    # Assert
    assert child.out.split() == ["answer", "False"]


@NEEDS_RSYNC
@pytest.mark.parametrize("target", ["nowhere.invalid:x", "rsync://nowhere.invalid/x"])
def test_rsync_to_another_machine_is_refused(target, guarded):
    # Arrange
    code = f"print(subprocess.run(['rsync', '-a', REAL, '{target}']).returncode)"
    # Act
    child = guarded(code)
    # Assert
    assert child.out == "255"


def test_the_real_rsync_is_refused_only_for_another_machine(guarded, tmp_path):
    # Arrange: a stand-in, so that nothing is contacted if the guard is missing
    _program(tmp_path / "real", "rsync", "exit 0")
    code = (
        "for target in ('/x', 'nowhere.invalid:x'):\n"
        "    print(error_of(subprocess.run, [REAL + '/rsync', '/y', target]))"
    )
    # Act
    child = guarded(code)
    # Assert
    assert child.out.split() == ["None", "PermissionError"]


@NEEDS_RSYNC
def test_rsync_on_this_machine_still_copies(guarded, tmp_path):
    # Arrange
    (tmp_path / "a").write_text("text")
    code = f"subprocess.run(['rsync', '{tmp_path}/a', '{tmp_path}/b'])"
    # Act
    guarded(code)
    # Assert
    assert (tmp_path / "b").read_text() == "text"


# --- connections of this interpreter -----------------------------------------


@pytest.mark.parametrize(
    "way",
    [
        "socket.socket(type=socket.SOCK_DGRAM).connect, ('192.0.2.1', 9)",
        "socket.socket(type=socket.SOCK_DGRAM).sendto, b'', ('192.0.2.1', 9)",
        "socket.create_connection, ('nowhere.invalid', 9), 0.2",
        "socket.gethostbyname, 'nowhere.invalid'",
        "socket.gethostbyaddr, '192.0.2.1'",
        "socket.getnameinfo, ('192.0.2.1', 9), 0",
    ],
)
def test_another_machine_is_refused(way, guarded):
    # Arrange
    code = f"print(error_of({way}), CALLS.exists())"
    # Act
    child = guarded(code)
    # Assert
    assert child.out == "PermissionError True"


def test_a_connection_on_this_machine_is_allowed(guarded):
    # Arrange
    code = (
        "with socket.create_server(('127.0.0.1', 0)) as server:\n"
        "    port = server.getsockname()[1]\n"
        "    line = socket.create_connection(('localhost', port), timeout=5)\n"
        "    print(line.getpeername()[0], CALLS.exists())"
    )
    # Act
    child = guarded(code)
    # Assert
    assert child.out == "127.0.0.1 False"


# --- keys --------------------------------------------------------------------


def test_the_keys_of_the_caller_are_gone(guarded, tmp_path):
    # Arrange: names only, pytest prints what it compares
    (tmp_path / ".ssh").mkdir()
    code = (
        f"seen = [n for n in {KEY_NAMES} if n in os.environ]\n"
        "print(seen, (Path.home() / '.ssh').exists())"
    )
    # Act
    child = guarded(code, **dict.fromkeys(KEY_NAMES, "made-up"), HOME=str(tmp_path))
    # Assert
    assert child.out == "[] False"


# --- what a package adds or allows -------------------------------------------


def test_a_package_adds_its_own_program_variable_and_prefix(guarded):
    # Arrange
    options = "programs=['launch'], clear=['^MY_PACKAGE_'], prefix='my-package-'"
    code = (
        "print(subprocess.run(['launch']).returncode, 'MY_PACKAGE_X' in os.environ,"
        " CALLS.parent.name.startswith('my-package-'))"
    )
    # Act
    child = guarded(code, options, MY_PACKAGE_X="1")
    # Assert
    assert (child.out, child.reached) == ("255 False True", "")


def test_a_package_allows_a_program_by_name(guarded):
    # Arrange
    code = (
        "subprocess.run(['docker', 'one'])\nsubprocess.run([REAL + '/docker', 'two'])\n"
        "print(error_of(subprocess.run, [REAL + '/nc']))"
    )
    # Act
    child = guarded(code, "allow_programs=['docker']")
    # Assert
    assert (child.out, child.reached) == ("PermissionError", "docker one\ndocker two\n")


@pytest.mark.parametrize("name", ["192.0.2.1", "3221225985"])
def test_a_package_allows_a_machine(name, guarded):
    # Arrange: the number is a name for 192.0.2.1 that needs no lookup elsewhere, and
    # connecting a datagram socket sends nothing
    code = (
        "for address in ('192.0.2.1', '192.0.2.2'):\n"
        "    line = socket.socket(type=socket.SOCK_DGRAM)\n"
        "    print(error_of(line.connect, (address, 9)) == 'PermissionError')"
    )
    # Act
    child = guarded(code, f"allow_hosts=['{name}']")
    # Assert
    assert child.out.split() == ["False", "True"]


def test_a_package_keeps_a_variable_that_looks_like_a_key(guarded):
    # Arrange
    code = "print([n for n in ('TEST_DSN', 'LIVE_DSN') if n in os.environ])"
    # Act
    child = guarded(code, "keep=['TEST_DSN']", TEST_DSN="made-up", LIVE_DSN="made-up")
    # Assert
    assert child.out == "['TEST_DSN']"


@pytest.mark.parametrize(
    ("option", "error"),
    [("programs='ssh'", "TypeError"), ("allow_programs=['/bin/x']", "ValueError")],
)
def test_a_wrong_argument_stops_the_tests(option, error, guarded):
    # Arrange
    code = "print('the tests ran')"
    # Act
    child = guarded(code, option)
    # Assert
    assert error in child.out


def test_a_second_call_only_adds(guarded):
    # Arrange
    code = (
        "os.environ['EXAMPLE_TOKEN'] = 'made-up'\n"
        "before = {**os.environ}\n"
        "isolate_tests({}, programs=['launch'])\n"
        "print(before == {**os.environ})\n"
        "print(error_of(subprocess.run, [REAL + '/ssh']))\n"
        "print(error_of(subprocess.run, [REAL + '/launch']))\n"
        "print(len(CALLS.read_text().splitlines()))"
    )
    # Act
    child = guarded(code)
    # Assert
    assert child.out.split() == ["True", "PermissionError", "PermissionError", "2"]


def test_the_folder_is_removed_at_the_end_but_not_by_a_forked_child(guarded):
    # Arrange
    code = (
        "if os.fork() == 0:\n    sys.exit()\n"
        "os.wait()\nprint(CALLS.parent, CALLS.parent.exists())"
    )
    # Act
    folder, existed = guarded(code).out.split()
    # Assert
    assert (existed, Path(folder).exists()) == ("True", False)


# --- in a package ------------------------------------------------------------


def test_a_test_that_reaches_out_fails_even_if_it_hides_the_error(package):
    # Arrange
    test = (
        "import subprocess\n\n\n"
        "def test_hides():\n    subprocess.run(['ssh', 'nowhere.invalid'])\n"
    )
    # Act
    done = package(test)
    # Assert
    assert "reached for another machine: ssh nowhere.invalid" in done.stdout


def test_a_test_may_ask_for_an_ssh_that_finds_nobody(package):
    # Arrange
    test = (
        "import subprocess\n\n\ndef test_asks(ssh_finds_nobody):\n"
        "    assert subprocess.run(['ssh', 'nowhere.invalid']).returncode == 255\n"
    )
    # Act
    done = package(test)
    # Assert
    assert (done.returncode, "1 passed" in done.stdout) == (0, True)


def test_a_package_that_does_not_ask_is_left_alone(package):
    # Arrange
    test = "import os\n\n\ndef test_sees():\n    assert 'EXAMPLE_TOKEN' in os.environ\n"
    # Act
    done = package(
        test, conftest="import scitex_dev.testing\n", EXAMPLE_TOKEN="made-up"
    )
    # Assert
    assert (done.returncode, "1 passed" in done.stdout) == (0, True)


def test_the_tests_stop_where_the_module_is_missing(package, tmp_path):
    # Arrange: an older scitex-dev without the module, and no plugin that needs it
    older = tmp_path / "older" / "scitex_dev" / "testing"
    older.mkdir(parents=True)
    (older / "__init__.py").touch()
    (older.parent / "__init__.py").touch()
    test = "def test_runs():\n    pass\n"
    alone = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    # Act
    done = package(test, python_path=older.parents[1], **alone)
    # Assert
    assert (done.returncode, "passed" in done.stdout) == (4, False)


# EOF
