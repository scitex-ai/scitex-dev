"""Run programs with an environment that inherits nothing by accident."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

import scitex_logging as slogging


class CouldNotRun(Exception):
    """Something other than a test stopped the run."""


def say(*words):
    """Tell the progress on standard error; standard output is for the report."""
    line = " ".join(str(w) for w in (time.strftime("%H:%M:%S"), *words))
    slogging.getPlainConsole(__name__).emit(line, stream=sys.stderr)


def clean_environment(**extra):
    """Nothing from the caller but what is named here: no SCITEX_*, no PG*, no tokens."""
    names = ("HOME", "USER", "LOGNAME", "TMPDIR")
    return {
        **{k: os.environ[k] for k in names if k in os.environ},
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        **extra,
    }


def run(command, log=None, check=True, timeout=1500, **options):
    options.setdefault("env", clean_environment())
    if "input" not in options:
        options["stdin"] = subprocess.DEVNULL
    done = subprocess.run(
        [str(part) for part in command],
        capture_output=True,
        text=True,
        timeout=timeout,
        **options,
    )
    if log:
        log.write_text(done.stdout + done.stderr)
    if check and done.returncode:
        start = " ".join(str(c) for c in command[:4])
        raise CouldNotRun(f"{start}: {(done.stderr or done.stdout)[-3000:]}")
    return done


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(text):
    """name -> version from the output of uv."""
    found = re.finditer(r"^([A-Za-z0-9._-]+)==(\S+)", text, re.M)
    return {normal(m[1]): m[2] for m in found}
