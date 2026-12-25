"""The commands that write a crontab never lose a line of the user.

Every test runs the real command in a real process. The only `crontab` on
its PATH is a small program in a temporary folder that keeps the table in a
file and notes each call, so the crontab of the machine is out of reach.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import scitex_dev
from scitex_dev._cli.cron import _crontab
from scitex_dev.jobs import _cron_block as cb

OWN = "0 2 * * * /home/me/backup.sh\n5 * * * * /home/me/mail.sh\n"

INSTALL_JOBS = ("dev", "cron", "install", "--all", "--yes")
INSTALL_CREDS = ("creds", "install-cron", "--yes")
INSTALL_BLOCK = ("ecosystem", "dev", "cron", "install", "--yes")
UNINSTALL_BLOCK = ("ecosystem", "dev", "cron", "uninstall", "--yes")
INSTALLERS = [INSTALL_JOBS, INSTALL_CREDS, INSTALL_BLOCK]
WRITERS = [
    *INSTALLERS,
    UNINSTALL_BLOCK,
    ("dev", "cron", "remove", "ci-watch", "--yes"),
    ("creds", "uninstall-cron", "--yes"),
]

# `-l` fails while the file `broken` exists, hangs while `slow` exists, and
# fails from the second time on while `breaks-later` exists.
_FAKE = """#!/bin/sh
echo "$*" >> {box}/calls
if [ "$1" != -l ]; then exec /bin/cat > {box}/table; fi
if [ -e {box}/broken ]; then echo "temporary failure" >&2; exit 1; fi
if [ -e {box}/slow ]; then exec /bin/sleep 5; fi
if [ -e {box}/breaks-later ]; then : > {box}/broken; fi
if [ ! -e {box}/table ]; then echo "no crontab for me" >&2; exit 1; fi
exec /bin/cat {box}/table
"""


class Box:
    """A home folder and a `crontab` program of its own."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.program = root / "bin" / "crontab"
        self.program.parent.mkdir()
        self.program.write_text(_FAKE.format(box=root))
        self.program.chmod(0o755)
        self.home = root / "home"
        self.home.mkdir()

    def put(self, text: str) -> None:
        (self.root / "table").write_text(text)

    def table(self) -> str:
        return (self.root / "table").read_text()

    def calls(self) -> list[str]:
        return (self.root / "calls").read_text().splitlines()

    def flag(self, name: str) -> None:
        (self.root / name).touch()

    def copies(self) -> list[Path]:
        folder = self.home / ".scitex" / "dev" / "runtime" / "crontab-copies"
        return sorted(folder.glob("*"))

    def python(self, *args: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": str(self.program.parent),
            "HOME": str(self.home),
            # The other packages may lie in a folder that only sys.path names.
            "PYTHONPATH": os.pathsep.join(
                [str(Path(scitex_dev.__file__).resolve().parents[1])]
                + [entry for entry in sys.path if entry]
            ),
        }
        return subprocess.run(
            [sys.executable, *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return self.python("-m", "scitex_dev", *args)

    def run_with_short_timeout(self, args, **kwargs) -> subprocess.CompletedProcess:
        """The `runner` seam: the program of this box, given up after 0.3 s."""
        kwargs["timeout"] = 0.3
        return subprocess.run([str(self.program), *args[1:]], **kwargs)


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def _managed(text: str) -> list[str]:
    return [line for line in text.splitlines() if cb.LINE_MARKER_PREFIX in line]


def _other(text: str, name: str) -> list[str]:
    return [line for line in _managed(text) if not line.endswith(f": {name}")]


# -- a crontab that could not be read ---------------------------------------


@pytest.mark.parametrize("command", INSTALLERS)
def test_the_crontab_program_of_the_test_is_the_one_that_is_used(box, command):
    # Arrange
    box.put(OWN)
    # Act
    box.run(*command)
    # Assert
    assert box.calls()[-1] == "-"


@pytest.mark.parametrize("command", WRITERS)
def test_an_unreadable_crontab_is_not_written(box, command):
    # Arrange
    box.put(OWN)
    box.flag("broken")
    # Act
    box.run(*command)
    # Assert
    assert (box.table(), set(box.calls())) == (OWN, {"-l"})


@pytest.mark.parametrize("command", WRITERS)
def test_an_unreadable_crontab_is_a_failed_command(box, command):
    # Arrange
    box.put(OWN)
    box.flag("broken")
    # Act
    result = box.run(*command)
    # Assert
    assert result.returncode == 1


@pytest.mark.parametrize("command", WRITERS)
def test_an_unreadable_crontab_is_named_with_its_reason(box, command):
    # Arrange
    box.put(OWN)
    box.flag("broken")
    # Act
    result = box.run(*command)
    # Assert
    assert (
        "could not be read ('crontab -l' exited 1: temporary failure)" in result.stderr
    )


def test_a_crontab_that_takes_too_long_is_not_taken_for_an_empty_one(box):
    # Arrange
    box.put(OWN)
    box.flag("slow")
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="timed out"):
        _crontab.read_crontab(runner=box.run_with_short_timeout)


@pytest.mark.parametrize("command", INSTALLERS)
def test_a_crontab_that_cannot_be_read_just_before_the_write_is_not_written(
    box, command
):
    # Arrange
    box.put(OWN)
    box.flag("breaks-later")
    # Act
    box.run(*command)
    # Assert
    assert box.table() == OWN


@pytest.mark.parametrize("command", INSTALLERS)
def test_a_user_without_a_crontab_gets_one(box, command):
    # Arrange — no table: the program answers "no crontab for me".
    # Act
    box.run(*command)
    # Assert
    assert "scitex-dev" in box.table()


@pytest.mark.parametrize("command", INSTALLERS)
def test_the_own_lines_stay_above_the_installed_ones(box, command):
    # Arrange
    box.put(OWN)
    # Act
    box.run(*command)
    # Assert
    assert box.table().startswith(OWN)


# -- the copy of the old text -----------------------------------------------


@pytest.mark.parametrize("command", INSTALLERS)
def test_the_old_text_is_saved_before_a_write(box, command):
    # Arrange
    box.put(OWN)
    # Act
    box.run(*command)
    # Assert
    assert [copy.read_text() for copy in box.copies()] == [OWN]


def test_only_the_user_can_read_the_copy(box):
    # Arrange
    box.put(OWN)
    # Act
    box.run(*INSTALL_JOBS)
    # Assert
    assert [stat.S_IMODE(os.stat(c).st_mode) for c in box.copies()] == [0o600]


def test_the_command_says_where_the_copy_is(box):
    # Arrange
    box.put(OWN)
    # Act
    result = box.run(*INSTALL_JOBS)
    # Assert
    assert [str(c) in result.stderr for c in box.copies()] == [True]


def test_without_a_copy_the_crontab_is_not_written(box):
    # Arrange — a file stands where the folder of the copies should be.
    box.put(OWN)
    runtime = box.home / ".scitex" / "dev" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "crontab-copies").write_text("")
    # Act
    box.run(*INSTALL_JOBS)
    # Assert
    assert box.table() == OWN


# -- one selected job -------------------------------------------------------


def test_installing_one_job_keeps_the_other_managed_lines(box):
    # Arrange
    box.put(OWN)
    box.run(*INSTALL_BLOCK)
    before = box.table()
    # Act
    box.run(*INSTALL_BLOCK, "--name", "ci-watch")
    # Assert
    assert box.table() == before


def test_installing_one_job_replaces_its_old_line(box):
    # Arrange
    box.put(OWN)
    box.run(*INSTALL_BLOCK)
    fresh = box.table()
    new_line = next(x for x in _managed(fresh) if x.endswith(": ci-watch"))
    box.put(fresh.replace(new_line, "1 1 * * * old # scitex-dev-ecosystem: ci-watch"))
    # Act
    box.run(*INSTALL_BLOCK, "--name", "ci-watch")
    # Assert
    assert box.table() == fresh


def test_installing_one_job_adds_its_missing_line_beside_the_others(box):
    # Arrange
    others = [
        "1 * * * * a # scitex-dev-ecosystem: pkg.a",
        "2 * * * * b # scitex-dev-ecosystem: pkg.b",
    ]
    box.put(OWN + "\n".join([cb.BLOCK_BEGIN, *others, cb.BLOCK_END]) + "\n")
    # Act
    box.run(*INSTALL_BLOCK, "--name", "ci-watch")
    # Assert
    assert (_other(box.table(), "ci-watch"), len(_managed(box.table()))) == (others, 3)


def test_installing_one_job_leaves_a_job_whose_name_only_begins_the_same(box):
    # Arrange
    longer = "1 * * * * x # scitex-dev-ecosystem: ci-watch-more"
    box.put("\n".join([cb.BLOCK_BEGIN, longer, cb.BLOCK_END]) + "\n")
    # Act
    box.run(*INSTALL_BLOCK, "--name", "ci-watch")
    # Assert
    assert _other(box.table(), "ci-watch") == [longer]


def test_installing_one_job_twice_over_leaves_one_line_of_it(box):
    # Arrange
    double = "1 1 * * * old # scitex-dev-ecosystem: ci-watch"
    box.put("\n".join([cb.BLOCK_BEGIN, double, double, cb.BLOCK_END]) + "\n")
    # Act
    box.run(*INSTALL_BLOCK, "--name", "ci-watch")
    # Assert
    assert len(_managed(box.table())) == 1


# -- a managed block with unclear borders -----------------------------------

_LINE = "1 * * * * a # scitex-dev-ecosystem: pkg.a\n"
_NO_END = f"{cb.BLOCK_BEGIN}\n{_LINE}{OWN}"
_TWO_BEGINS = f"{cb.BLOCK_BEGIN}\n{_LINE}{OWN}{cb.BLOCK_BEGIN}\n{_LINE}{cb.BLOCK_END}\n"
_BLOCK_COMMANDS = [
    INSTALL_BLOCK,
    (*INSTALL_BLOCK, "--name", "ci-watch"),
    UNINSTALL_BLOCK,
]


@pytest.mark.parametrize("damaged", [_NO_END, _TWO_BEGINS])
@pytest.mark.parametrize("command", _BLOCK_COMMANDS)
def test_a_damaged_block_is_not_touched(box, command, damaged):
    # Arrange
    box.put(damaged)
    # Act
    box.run(*command)
    # Assert
    assert (box.table(), box.calls()) == (damaged, ["-l"])


@pytest.mark.parametrize(
    "damaged, words", [(_NO_END, "has no END line"), (_TWO_BEGINS, "has 2 BEGIN lines")]
)
@pytest.mark.parametrize("command", _BLOCK_COMMANDS)
def test_a_damaged_block_is_a_failed_command_that_says_so(box, command, damaged, words):
    # Arrange
    box.put(damaged)
    # Act
    result = box.run(*command)
    # Assert
    assert (result.returncode, words in result.stderr) == (1, True)


def test_the_preview_of_an_uninstall_names_a_damaged_block(box):
    # Arrange
    box.put(_NO_END)
    # Act
    result = box.run(*UNINSTALL_BLOCK[:-1], "--dry-run")
    # Assert
    assert (result.returncode, "has no END line" in result.stderr) == (1, True)


_RETIRE = (
    "from scitex_dev._cli.ecosystem._cmds._up_cron_retire import retire_cron_block;"
    "retire_cron_block(yes=True, echo=print)"
)


def test_the_reconcile_does_not_touch_a_damaged_block(box):
    # Arrange
    box.put(_NO_END)
    # Act
    box.python("-c", _RETIRE)
    # Assert
    assert box.table() == _NO_END


def test_the_reconcile_says_that_the_block_is_damaged(box):
    # Arrange
    box.put(_NO_END)
    # Act
    result = box.python("-c", _RETIRE)
    # Assert
    assert "cron: ERROR the managed block" in result.stdout


def test_the_reconcile_does_not_call_an_unreadable_crontab_correct(box):
    # Arrange
    box.put(OWN)
    box.flag("broken")
    # Act
    result = box.python("-c", _RETIRE)
    # Assert
    assert "cron: ERROR reading crontab" in result.stdout


# -- a job is named by its whole name ---------------------------------------

_ONE = "1 * * * * a # scitex-dev-ecosystem: one"
_ONE_B = "2 * * * * b # scitex-dev-ecosystem: one-b"
_BOTH = "\n".join([cb.BLOCK_BEGIN, _ONE, _ONE_B, cb.BLOCK_END]) + "\n"
_CRON = ("ecosystem", "dev", "cron")


def test_uninstalling_one_job_leaves_a_job_whose_name_only_begins_the_same(box):
    # Arrange
    box.put(_BOTH)
    # Act
    box.run(*_CRON, "uninstall", "--name", "one", "--yes")
    # Assert
    assert _managed(box.table()) == [_ONE_B]


def test_disabling_one_job_leaves_a_job_whose_name_only_begins_the_same(box):
    # Arrange
    box.put(_BOTH)
    # Act
    box.run(*_CRON, "disable", "one", "--yes")
    # Assert
    assert _managed(box.table()) == [cb.DISABLED_PREFIX + _ONE, _ONE_B]


def test_enabling_one_job_leaves_a_job_whose_name_only_begins_the_same(box):
    # Arrange
    parked = cb.DISABLED_PREFIX + _ONE_B
    box.put(_BOTH.replace(_ONE, cb.DISABLED_PREFIX + _ONE).replace(_ONE_B, parked))
    # Act
    box.run(*_CRON, "enable", "one", "--yes")
    # Assert
    assert _managed(box.table()) == [_ONE, parked]


def test_a_job_is_not_reported_as_there_because_of_a_longer_name():
    # Arrange
    text = f"{cb.BLOCK_BEGIN}\n{_ONE_B}\n{cb.BLOCK_END}\n"
    # Act
    state = cb.is_line_enabled(text, "one")
    # Assert
    assert state is None


@pytest.mark.parametrize(
    "command",
    [
        ("dev", "cron", "remove", "ci-watch", "--yes"),
        ("dev", "cron", "install", "ci-watch", "--yes"),
    ],
)
def test_a_single_managed_line_with_a_longer_name_stays(box, command):
    # Arrange
    longer = "2 * * * * b # scitex-dev cron: ci-watch-more\n"
    box.put("1 * * * * a # scitex-dev cron: ci-watch\n" + longer)
    # Act
    box.run(*command)
    # Assert
    assert longer in box.table()


# -- the preview of one selected job ----------------------------------------


def test_the_preview_of_one_job_is_the_crontab_that_the_install_writes(box):
    # Arrange
    box.put(OWN + _BOTH)
    preview = box.run(*_CRON, "install", "--name", "ci-watch", "--dry-run").stdout
    # Act
    box.run(*_CRON, "install", "--name", "ci-watch", "--yes")
    # Assert
    assert preview == box.table()


def test_the_preview_of_one_job_writes_nothing(box):
    # Arrange
    box.put(OWN + _BOTH)
    # Act
    box.run(*_CRON, "install", "--name", "ci-watch", "--dry-run")
    # Assert
    assert box.calls() == ["-l"]


def test_the_preview_of_one_job_says_when_the_crontab_could_not_be_read(box):
    # Arrange
    box.put(OWN)
    box.flag("broken")
    # Act
    result = box.run(*_CRON, "install", "--name", "ci-watch", "--dry-run")
    # Assert
    assert "the crontab could not be read" in result.stderr


def test_the_preview_of_one_job_names_a_damaged_block(box):
    # Arrange
    box.put(_NO_END)
    # Act
    result = box.run(*_CRON, "install", "--name", "ci-watch", "--dry-run")
    # Assert
    assert (result.returncode, "has no END line" in result.stderr) == (1, True)


# EOF
