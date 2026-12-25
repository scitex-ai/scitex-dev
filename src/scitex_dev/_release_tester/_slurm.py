"""The part for the host: run the tester on a compute node through Slurm and keep the results."""

from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from pathlib import Path

from ._shell import say

HERE = Path(__file__).resolve().parent
RESULTS = Path("~/.scitex/dev/runtime/release-tests")
KEEP_DAYS = 30
STAMP = "%Y%m%dT%H%M%SZ"
# In the folder of every run: the name of the command that made it.
MARK = ".scitex-dev-run"
COMMAND = "test-releases"
# The guards as agents get them: the newest develop of this repository.
GUARDS_REPOSITORY = Path("~/.dotfiles")
GUARDS_FOLDER = "src/.scitex/agent-container/agents/_shared/to_home"
CACHE = "~/.cache/daily-scitex-tester"  # as in seams.yaml
# On the node: unpack standard input, run, send the folder out/ back on standard output.
ON_NODE = r"""
import os, subprocess, sys, tarfile, tempfile
base = os.path.expanduser("~/.cache/tmp")
os.makedirs(base, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="rt-", dir=base, ignore_cleanup_errors=True) as folder:
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as sent:
        sent.extractall(folder, filter="tar")
    keep = ("HOME", "USER", "LOGNAME")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":/usr/local/bin:/usr/bin:/bin"
    env["TMPDIR"] = os.path.join(folder, "tmp")
    os.makedirs(env["TMPDIR"])
    command = "nice -n 10 uv run --no-project --python 3.12 --with pyyaml --with scitex-logging==" + sys.argv[1] + " python -m release_tester"
    code = subprocess.run(command.split(), cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=sys.stderr).returncode
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as back:
        if os.path.isdir(os.path.join(folder, "out")):
            back.add(os.path.join(folder, "out"), arcname="out")
sys.exit(code)
"""


def new_run_folder(results, now, command):
    """Make the folder of a run, with the mark that lets this command delete it later."""
    folder = results / now.strftime(STAMP)
    folder.mkdir(parents=True)
    (folder / MARK).write_text(command + "\n")
    return folder


def _made_by(folder):
    """The command that made this folder, or None when it has no mark."""
    try:
        return (folder / MARK).read_text(errors="replace").strip()
    except OSError:
        return None


def delete_old_results(results, now, command, keep_days=KEEP_DAYS):
    """Delete the runs of ``command`` that are older than ``keep_days``; return their names.

    The name of a folder proves nothing: only the mark of this command allows to delete it.
    """
    deleted, unmarked = [], 0
    for folder in sorted(results.glob("*")):
        if not re.fullmatch(r"\d{8}T\d{6}Z", folder.name) or folder.is_symlink():
            continue
        started = datetime.strptime(folder.name, STAMP).replace(tzinfo=timezone.utc)
        if now - started <= timedelta(days=keep_days):
            continue
        maker = _made_by(folder)
        if maker == command:
            shutil.rmtree(folder)
            deleted.append(folder.name)
        elif maker is None:
            unmarked += 1
    if unmarked:
        say(f"kept, no {MARK} in them: {unmarked} old folder(s) in {results}")
    return deleted


def srun_command(host, cpus=8, memory=16, minutes=120):
    size = [f"-c{cpus}", f"--mem={memory}G", f"--time={minutes}"]
    # The version of this machine: a broken new release must not stop the tester itself.
    logging = version("scitex-logging")
    where = ["-w", host, "--chdir=/tmp", "--job-name=release-tests"]
    return ["srun", "--quiet", "-n1", *size, *where, "python3", "-c", ON_NODE, logging]


def export_guards(folder, log):
    """The guards of the newest develop. Without them the seam "guards" is not tested."""
    git = ["git", "-C", str(GUARDS_REPOSITORY.expanduser())]
    options = {"stderr": log, "timeout": 120}
    try:
        subprocess.run(
            [*git, "fetch", "-q", "origin", "develop"], check=True, **options
        )
        commit = subprocess.check_output([*git, "rev-parse", "FETCH_HEAD"], **options)
        commit = commit.decode().strip()
        wanted = [f"{commit}:{GUARDS_FOLDER}", ".claude/hooks", ".claude/settings.json"]
        packed = folder / "guards.tar"
        subprocess.run(
            [*git, "archive", "-o", str(packed), *wanted], check=True, **options
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write(f"guards not sent: {error}\n")
        log.flush()
        return None
    out = folder / "guards"
    with tarfile.open(packed) as files:
        files.extractall(out)
    (out / "COMMIT").write_text(commit + "\n")
    return out


def start(host, results=RESULTS):
    """Run once. Return (exit code, folder of the results)."""
    now = datetime.now(timezone.utc)
    results = Path(results).expanduser().resolve()
    folder = new_run_folder(results, now, COMMAND)
    delete_old_results(results, now, COMMAND)
    with (folder / "run.log").open("w") as log, tempfile.TemporaryDirectory() as tmp:
        guards = export_guards(Path(tmp), log)
        job = subprocess.Popen(
            srun_command(host),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        )
        try:
            with tarfile.open(fileobj=job.stdin, mode="w|") as sent:
                sent.add(HERE, arcname="release_tester", filter=_without_caches)
                if guards:
                    sent.add(guards, arcname="guards")
            job.stdin.close()
            with tarfile.open(fileobj=job.stdout, mode="r|") as back:
                back.extractall(folder)
            job.stdout.read()  # to the end, or srun waits a minute
        except (OSError, tarfile.TarError) as error:
            log.write(f"no results came back: {error}\n")
            log.flush()
        code = job.wait()
        if not (folder / "out/result.json").is_file():
            code = 3  # Slurm or the machine failed, not a test
            _delete_work(host, log)
        log.write(f"exit code {code}\n")
    return code, folder


def _without_caches(entry):
    return None if "__pycache__" in entry.name else entry


def _delete_work(host, log):
    """A cancelled job cannot delete its own work folder (several GB). The lock spares an active run."""
    ssh = ["ssh", "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host]
    try:
        subprocess.run(
            [*ssh, f"cd {CACHE} && flock -n lock rm -rf work"],
            stdout=log,
            stderr=log,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write(f"work folder on {host} not deleted: {error}\n")
