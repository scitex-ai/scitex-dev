"""The seam "plain install": do the commands work for a user who installs without extras?

The big environment has every package and many extras, so a command that needs one of them
without saying so works there and fails for the user.
"""

from __future__ import annotations

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from ._judge import COUNTS
from ._shell import CouldNotRun, clean_environment, normal, pins, run


def judge_command(exit_code, output):
    """State and the lines to show for one command that must work."""
    lines = [x[:400] for x in output.splitlines() if x.strip()]
    if exit_code is None:
        return "failed", ["stopped by the time limit", *lines[-4:]]
    if exit_code:
        return "failed", [f"exit {exit_code}", *lines[-4:]]
    if any(x.startswith("Traceback (most recent call last)") for x in lines):
        return "failed", ["exit 0, but it shows a traceback", *lines[-4:]]
    if not lines:
        return "failed", ["exit 0, but it says nothing"]
    return "passed", []


def group_names(listing):
    """The commands that ``PROGRAM --json`` names."""
    return sorted(json.loads(listing)["data"]["commands"])


def ask_commands(program, commands, folder, limit, jobs):
    """Run the listed commands, and --help of every command that the program names."""
    home = folder / "home"
    home.mkdir()
    path = f"{program.parent}:/usr/local/bin:/usr/bin:/bin"
    env = clean_environment(HOME=str(home), PATH=path)

    def ask(words):
        begin = time.monotonic()
        try:
            done = run([program, *words], check=False, timeout=limit, env=env, cwd=home)
            code, output = done.returncode, done.stdout + done.stderr
        except subprocess.TimeoutExpired as error:
            code, output = None, (error.stdout or b"").decode(errors="replace")
        state, lines = judge_command(code, output)
        return {
            "command": " ".join([program.name, *words]),
            "state": state,
            "lines": lines,
            "seconds": round(time.monotonic() - begin, 1),
        }

    listing = run([program, "--json"], check=False, timeout=limit, env=env, cwd=home)
    try:
        groups = [[name, "--help"] for name in group_names(listing.stdout)]
    except (ValueError, KeyError, TypeError) as error:
        raise CouldNotRun(f"{program.name} --json does not list its commands: {error}")
    with ThreadPoolExecutor(jobs) as pool:
        return list(pool.map(ask, [*(c.split() for c in commands), *groups]))


def check_plain_install(plan, environment, work, out):
    """Install one package as a user does, without extras, and use its commands."""
    todo = plan["plain_install"]
    package = normal(todo["package"])
    newest = environment.newest[package]
    base = {"id": "plain-install", "seam": "plain install", "package": package}
    base["version"] = newest
    begin, folder = time.monotonic(), work / "plain"
    try:
        folder.mkdir()
        venv = folder / "venv"
        uv = [environment.uv, "venv", "--no-config", "-q", "--python", plan["python"]]
        run([*uv, venv])
        python = venv / "bin/python"
        install = [environment.uv, "pip", "install", "--no-config", "--python", python]
        install += ["--torch-backend", "cpu", f"{package}=={newest}"]
        run(install, log=out / "logs/plain-install.log")
        frozen = run([environment.uv, "pip", "freeze", "--python", python]).stdout
        limit, jobs = todo["command_timeout"], plan["jobs"]
        program = venv / "bin" / todo["program"]
        asked = ask_commands(program, todo["commands"], folder, limit, jobs)
    except (CouldNotRun, OSError, subprocess.TimeoutExpired) as error:
        return {**base, "state": "could not run", "reason": str(error)[-1500:]}
    failures = [
        {"test": a["command"], "state": "failed", "lines": a["lines"]}
        for a in asked
        if a["state"] == "failed"
    ]
    counts = dict.fromkeys(COUNTS, 0)
    counts.update(passed=len(asked) - len(failures), failed=len(failures))
    return {
        **base,
        "state": "failed" if failures else "passed",
        "seconds": round(time.monotonic() - begin),
        "counts": counts,
        "failures": failures,
        "not_tested": [],
        "installed": pins(frozen),
        "commands": asked,
    }
