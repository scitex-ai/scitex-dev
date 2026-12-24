"""Install one release into an environment of its own and collect what the reader needs."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .._release_tester._shell import clean_environment, run

HERE = Path(__file__).resolve().parent
PYTHON = "3.12"


def install(requirement, folder):
    """Return the Python of a new environment that holds this release."""
    uv = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
    env = clean_environment(UV_CONCURRENT_BUILDS="2", UV_CONCURRENT_INSTALLS="2")
    run([uv, "venv", "--no-config", "-q", "--python", PYTHON, folder], env=env)
    python = folder / "bin/python"
    options = ["--no-config", "-q", "--torch-backend", "cpu", "--python", python]
    # The version is minutes old at times; an index page from the cache may not have it.
    run([uv, "pip", "install", *options, "--refresh", requirement], env=env)
    return python


def collect(python, package, module, out, home):
    """Fill OUT with pages, source, commands and the findings of a program.

    HOME is an empty folder: programs of the package run, and must not see ours.
    """
    home.mkdir(parents=True, exist_ok=True)
    env = clean_environment(HOME=str(home), SCITEX_DEV_CURRENCY_SEVERITY="silent")
    env["PATH"] = f"{Path(python).parent}:{env['PATH']}"
    for script in ("_collect.py", "_check_pages.py"):
        command = [python, HERE / script, package, module, out]
        run(command, env=env, cwd=home, timeout=3600)
    facts = json.loads((out / "collected.json").read_text())
    machine = json.loads((out / "machine.json").read_text())
    return facts, machine
