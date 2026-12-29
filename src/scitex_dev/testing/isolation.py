"""No test reaches another machine or sees the keys of the person who runs it.

A package turns the guard on with one call at the top of ``tests/conftest.py``,
before it imports anything of its own::

    from scitex_dev.testing.isolation import isolate_tests

    isolate_tests(globals())

Nothing else turns it on: installing scitex-dev does not. Do not wrap the import in
``try``: where the module is missing, the tests must stop, not run unguarded.

What the call does, for the rest of the process:

- Key-like variables (tokens, passwords, agent sockets, ...) leave the environment,
  and ``HOME`` is an empty folder. A test sets the made-up values it needs.
- First on ``PATH`` lies a stand-in for each program in ``REMOTE_PROGRAMS``. It notes
  the call and exits 255, whatever the target. Only ``ssh -G`` and ``ssh -O check``
  are answered, and ``rsync`` still copies on this machine.
- This interpreter refuses connections and name lookups to other machines, and the
  real listed programs, also when they are called by full path, on a ``PATH`` of the
  test, or inside a shell command. The error is a ``PermissionError``. Loopback and
  Unix sockets stay open.
- git speaks to local repositories only (``GIT_ALLOW_PROTOCOL=file``).
- The fixture ``no_test_reaches_another_machine`` fails the test that made such a
  call, even if the test hides the error. A test that wants an answer puts a stand-in
  of its own in front; ``ssh_finds_nobody`` is one.

Known limits:

- Only this interpreter is watched. A connection that a child interpreter or a program
  not listed opens is not seen. Neither is a listed program that a script file or a
  child starts by its full path.
- A C library that opens its own connection (libpq, grpc) is not seen; only its
  settings from the environment are taken away.
- Shell commands are not parsed, only searched word by word. A path put together inside
  the shell, or a ``PATH`` set there, is not seen. A command that only names a listed
  program by its full path (``test -x /usr/bin/ssh``) is refused too.
- Loopback is open, so a tunnel or proxy that listens there leads outside.
- A name given to ``socket.connect`` or ``sendto`` directly is looked up by Python
  before the call can be refused. ``getaddrinfo`` and ``create_connection`` are refused
  before the lookup.
- A stand-in exists also for a program this machine does not have, so
  ``shutil.which("docker")`` no longer tells whether it is installed.
- A stand-in that a test puts in front wins by design, also a wrong one.
- Keys are recognised by the name of the variable. A key under another name stays, and
  a file read by its absolute path is not hidden. What a pytest plugin read before the
  call is not taken back.
- A call made during collection, or by a background process after its test has ended, is
  charged to the next test, or to none after the last.
- POSIX systems only; elsewhere ``isolate_tests`` raises.
"""

from __future__ import annotations

import atexit
import ipaddress
import os
import re
import shlex
import shutil
import site
import socket
import sys
import tempfile
from pathlib import Path

try:
    import pytest
except ImportError as error:  # no fallback: without the guard no test may run
    raise ImportError(
        "scitex_dev.testing.isolation needs pytest; "
        "install with: pip install 'scitex-dev[all]'"
    ) from error

__all__ = [
    "REMOTE_PROGRAMS",
    "isolate_tests",
    "no_test_reaches_another_machine",
    "ssh_finds_nobody",
]

#: Programs that open a session elsewhere or talk to a scheduler. `rsync` is handled
#: apart, because it also copies on this machine.
REMOTE_PROGRAMS = tuple(
    "ssh scp sftp autossh mosh curl wget gh nc ncat rclone docker podman kubectl "
    "aws gcloud psql pg_dump pg_restore pg_basebackup pg_isready createdb dropdb "
    "redis-cli telnet socat ftp sbatch srun salloc squeue sacct sacctmgr scancel scontrol sinfo "
    "qsub qstat qdel qacct qrsh qalter".split()
)

_KEY_LIKE = (
    r"API_?KEY|(^|_)KEYS?$|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIAL|BEARER"
    r"|COOKIE|(^|_)(PASS|PAT|DSN)$|DATABASE_URL|ASKPASS|^SSH_A|^GNUPGHOME$"
    r"|^(AWS|RCLONE|CLOUDSDK)_|^GIT_(SSH|CONFIG)|^RSYNC_RSH$|^PGPASSFILE$"
    r"|^(KUBECONFIG|NETRC|DOCKER_CONFIG|DOCKER_HOST|CONTAINER_HOST|GH_CONFIG_DIR)$"
    r"|^XDG_\w+_HOME$|^(BASH_ENV|ENV)$|^SCITEX_DIR$"
    # libpq reads these itself and connects without Python seeing it.
    r"|^PG(HOST|HOSTADDR|PORT|USER|DATABASE|SERVICE|SERVICEFILE|SYSCONFDIR"
    r"|PASSWORD|PASSFILE)$"
)

_SYSTEM_DIRS = ("/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")

#: Programs whose arguments are commands themselves.
_RUNS_ITS_ARGUMENTS = frozenset(
    "sh bash dash ash zsh ksh busybox env timeout nohup nice ionice setsid stdbuf "
    "time xargs sudo".split()
)
_BETWEEN_WORDS = re.compile(r"[\s;|&()<>{}`$\"'=]+")

# `ssh -G HOST` and `ssh -O check HOST` ask this machine only: no configuration and no
# open connection of the caller is there to be found.
_SSH_LOCAL = """\
for arg; do third=$second; second=$last; last=$arg; done
[ "$second" = -G ] && { echo "hostname $last"; exit 0; }
[ "$third $second" = "-O check" ] && exit 255
"""


class _Guard:
    """The one guard of this process; an audit hook cannot be removed again."""

    def __init__(self, prefix: str):
        self.folder = Path(tempfile.mkdtemp(prefix=prefix))
        atexit.register(self._remove, os.getpid())
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        self.calls = self.folder / "calls"
        self.programs: set[str] = set()
        self.allowed_programs: set[str] = set()
        self.allowed_hosts: set[str] = set()
        self.patterns: set[str] = set()
        #: every path of a refused program -> its name
        self.paths: dict[str, str] = {}

        # Child interpreters keep finding packages installed with `pip install --user`.
        os.environ["PYTHONUSERBASE"] = site.getuserbase()
        os.environ["HOME"] = str(self.folder / "home")
        Path(os.environ["HOME"]).mkdir()
        os.environ["GIT_ALLOW_PROTOCOL"] = "file"
        self.first_path = os.environ.get("PATH", os.defpath)
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.first_path}"

    def _remove(self, owner: int) -> None:
        if os.getpid() == owner:  # not a forked child
            shutil.rmtree(self.folder, ignore_errors=True)

    def clear(self, patterns, keep) -> None:
        """Remove variables; a pattern seen before may not take a test's own value."""
        for pattern in set(patterns) - self.patterns:
            for name in [n for n in os.environ if re.search(pattern, n, re.IGNORECASE)]:
                if name not in keep:
                    del os.environ[name]
            self.patterns.add(pattern)

    def refuse(self, programs, allowed) -> None:
        self.programs.update(programs)
        self.allowed_programs.update(allowed)
        paths: dict[str, str] = {}
        for name in self.programs - self.allowed_programs:
            self._write_stand_in(name)
            paths.update(dict.fromkeys(self._copies(name), name))
        for name in self.allowed_programs:
            (self.bin / name).unlink(missing_ok=True)
            for path in self._copies(name):
                paths.pop(path, None)
        self.paths = paths

    def _copies(self, name):
        """Every copy, not only the first on PATH: a test may name another one."""
        for folder in [*self.first_path.split(os.pathsep), *_SYSTEM_DIRS]:
            found = shutil.which(name, path=folder) if folder else None
            if not found:
                continue
            yield os.path.abspath(found)
            target = os.path.realpath(found)
            # Not where one file serves many names: that may be the shell as well.
            if name in os.path.basename(target):
                yield target

    def _write_stand_in(self, name: str) -> None:
        refuse = (
            f"printf '%s\\n' \"${{0##*/}} $*\" >> {shlex.quote(str(self.calls))}\n"
            'echo "refused: a test called ${0##*/} $*" >&2\n'
            "exit 255\n"
        )
        text = "#!/bin/sh\n"
        if name == "rsync":
            real = shutil.which("rsync", path=self.first_path)
            if not real:
                return
            text += "remote() {\n" + refuse + "}\n"
            text += (
                'for arg; do case $arg in [-/.]*) ;; *:*) remote "$@" ;; esac; done\n'
            )
            text += f'exec {shlex.quote(real)} "$@"\n'
        else:
            text += (_SSH_LOCAL if name == "ssh" else "") + refuse
        program = self.bin / name
        program.write_text(text, encoding="utf-8")
        program.chmod(0o755)

    # --- what this interpreter does itself, without a stand-in -------------------

    def is_open(self, host) -> bool:
        if isinstance(host, (bytes, bytearray)):
            host = host.decode()
        if host in (None, "", "localhost", socket.gethostname()):
            return True
        if host.lower() in self.allowed_hosts:
            return True
        try:
            address = ipaddress.ip_address(host.split("%")[0])
        except ValueError:
            return False
        address = getattr(address, "ipv4_mapped", None) or address
        if address.is_loopback or address.is_unspecified:
            return True
        return any(str(address) in _addresses(name) for name in self.allowed_hosts)

    def program(self, program, args, env, lookup_env) -> str | None:
        """The path of the refused program that this call would start, if any."""
        if isinstance(program, int):  # an open file
            program = f"/proc/self/fd/{program}"
        program = os.fsdecode(program)
        args = [os.fsdecode(arg) for arg in args][1:]
        found = self._refused(program, args, _path_of(lookup_env))
        if found or os.path.basename(program) not in _RUNS_ITS_ARGUMENTS:
            return found
        return self.command(" ".join(args), env)

    def command(self, command, env=None) -> str | None:
        """The same for a shell command."""
        words = [w for w in _BETWEEN_WORDS.split(os.fsdecode(command)) if w]
        path = _path_of(env)
        return next((f for w in words if (f := self._refused(w, words, path))), None)

    def _refused(self, program, args, path) -> str | None:
        found = shutil.which(program, path=path)
        if not found:
            return None
        name = self.paths.get(os.path.abspath(found)) or self.paths.get(
            os.path.realpath(found)
        )
        if name == "rsync" and not any(
            ":" in arg and arg[0] not in "-/." for arg in args
        ):
            return None
        return found if name else None

    def refusal(self, event: str, args) -> str | None:
        """What to refuse of an audit event, or None."""
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            line, address = args
            if line.family not in (socket.AF_INET, socket.AF_INET6) or not address:
                return None  # stays on this machine, or was checked when it connected
            target = None if self.is_open(address[0]) else address[0]
        elif event == "socket.getnameinfo":
            target = None if self.is_open(args[0][0]) else args[0][0]
        elif event.startswith("socket."):
            target = None if self.is_open(args[0]) else args[0]
        elif event == "subprocess.Popen":
            program, argv, _, env = args
            target = self.program(program, argv, env, env)
        elif event == "os.system":
            target = self.command(args[0])
        else:  # os.exec, os.posix_spawn: looked up on the PATH of this process
            target = self.program(*args, None)
        return f"{event} {target}" if target else None


_WATCHED = frozenset(
    "socket.connect socket.sendto socket.sendmsg socket.getaddrinfo "
    "socket.gethostbyname socket.gethostbyaddr socket.getnameinfo "
    "subprocess.Popen os.system os.exec os.posix_spawn".split()
)
_guard: _Guard | None = None


def _addresses(host: str) -> set:
    try:
        return {entry[4][0] for entry in socket.getaddrinfo(host, None)}
    except OSError:
        return set()


def _path_of(env) -> str:
    if env is None:
        env = os.environ
    path = env.get("PATH")
    if path is None and env is not os.environ:
        path = env.get(b"PATH")
    return os.defpath if path is None else os.fsdecode(path)


def _refuse_other_machines(event, args, watched=_WATCHED):
    """Audit hook."""
    if event not in watched:
        return
    what = _guard.refusal(event, args)
    if what:
        with open(_guard.calls, "a", encoding="utf-8") as calls:
            calls.write(what + "\n")
        raise PermissionError(f"refused: a test reached for another machine: {what}")


@pytest.fixture(autouse=True)
def no_test_reaches_another_machine():
    """Fail the test that called a remote program or address without a stand-in.

    The value is the file with the calls noted so far. A test that makes such a call
    on purpose reads that file and removes it.
    """
    if _guard is None:
        pytest.fail("the guard is off: tests/conftest.py must call isolate_tests()")
    calls = _guard.calls
    yield calls
    if calls.exists():
        text = calls.read_text(encoding="utf-8").strip()
        calls.unlink()
        pytest.fail(f"the test reached for another machine: {text[:400]}")


@pytest.fixture
def ssh_finds_nobody(tmp_path):
    """An `ssh` of the test's own that answers like an unreachable machine."""
    folder = tmp_path / "ssh-finds-nobody"
    folder.mkdir()
    program = folder / "ssh"
    program.write_text(
        "#!/bin/sh\necho 'ssh: Could not resolve hostname' >&2\nexit 255\n"
    )
    program.chmod(0o755)
    before = os.environ["PATH"]
    os.environ["PATH"] = f"{folder}{os.pathsep}{before}"
    yield
    os.environ["PATH"] = before


def isolate_tests(
    namespace: dict,
    *,
    prefix: str = "isolated-tests-",
    programs=(),
    clear=(),
    keep=(),
    allow_programs=(),
    allow_hosts=(),
) -> None:
    """Turn the guard on for this process and give the conftest its two fixtures.

    Every exception is an argument, so a reader of the conftest sees it. A later call
    in the same process (a second conftest) only adds to the first.

    Parameters
    ----------
    namespace
        ``globals()`` of the conftest. The fixtures are put there.
    prefix
        Start of the name of the temporary folder. Only the first call sets it.
    programs
        Names of further programs to refuse.
    clear
        Regular expressions for the names of further variables to remove. They are
        searched for in the name, without regard to case.
    keep
        Exact names of variables to leave alone although they look like keys, for
        example the address of a disposable test database.
    allow_programs
        Names of refused programs that the tests may run.
    allow_hosts
        Names or addresses of other machines that the tests may connect to.
    """
    global _guard
    lists = (programs, clear, keep, allow_programs, allow_hosts)
    if any(isinstance(given, (str, bytes)) for given in lists):
        raise TypeError("isolate_tests takes lists of names, not a single string")
    programs, allow_programs = set(programs), set(allow_programs)
    if any(not n or os.path.basename(n) != n for n in programs | allow_programs):
        raise ValueError("isolate_tests takes names of programs, not paths")
    if os.name != "posix":
        raise RuntimeError("isolate_tests needs a POSIX system")

    first = _guard is None
    if first:
        _guard = _Guard(prefix)
    _guard.clear([_KEY_LIKE, *clear], set(keep))
    _guard.refuse({*REMOTE_PROGRAMS, "rsync", *programs}, allow_programs)
    _guard.allowed_hosts.update(host.lower() for host in allow_hosts)
    if first:
        sys.addaudithook(_refuse_other_machines)
    namespace["no_test_reaches_another_machine"] = no_test_reaches_another_machine
    namespace["ssh_finds_nobody"] = ssh_finds_nobody


# EOF
