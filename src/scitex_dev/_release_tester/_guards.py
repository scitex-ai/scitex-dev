"""The seams "guards": does every registered guard stop what it is there to stop?

Asked for the copy that agents get, and for the copy that the sessions of this host use.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from ._judge import COUNTS, judge_guard
from ._shell import CouldNotRun, run

HERE = Path(__file__).resolve().parent


def judge_answers(answers):
    """Counts, failures and untested guards from the answers of ``_ask_guards``."""
    counts, failures, untested = dict.fromkeys(COUNTS, 0), [], []
    for answer in answers:
        name = answer["guard"] or answer["command"]
        test = f"{name} [{answer['matcher']}]"
        if "no_case" in answer:
            counts["not_tested"] += 1
            kind, reason = answer["no_case"]
            untested.append({"test": test, "kind": kind, "reason": reason})
            continue
        if "can_never_block" in answer:
            counts["failed"] += 1
            lines = ["can never block: " + answer["can_never_block"]]
            failures.append({"test": test, "state": "failed", "lines": lines})
            continue
        bad, harmless = answer["bad"], answer["harmless"]
        state, reason = judge_guard(bad["exit"], harmless["exit"])
        counts[state] += 1
        if state == "failed":
            shown = harmless if bad["exit"] == 2 else bad
            failures.append(
                {
                    "test": test,
                    "state": state,
                    "lines": [reason, *shown["says"].splitlines()[:6]],
                    "asked": answer["asked"],
                }
            )
    return {"counts": counts, "failures": failures, "not_tested": untested}


def check_guards(folder, image, work, log):
    """The guards of the agents. ``folder`` holds .claude/ as they get it and COMMIT."""
    base = {"id": "guards", "seam": "guards", "package": "dotfiles"}
    if not (folder / ".claude/settings.json").is_file():
        reason = "the guards were not sent along"
        return {**base, "state": "not tested", "reason": reason, "not_tested": []}
    base["version"] = (folder / "COMMIT").read_text().strip()
    home = work / "guards"
    shutil.copytree(folder, home)
    # In the image: with the programs and the PATH that agents have.
    prefix = image.join(home) if image.file else []
    return {**_ask(base, home, home, prefix, log), "in_image": bool(image.file)}


def check_host_guards(home, work, log):
    """The guards of the sessions on this host, in place, with the real home."""
    base = {"id": "guards-host", "seam": "guards of the host", "package": "dotfiles"}
    base["host"] = platform.node()
    if not (home / ".claude/settings.json").is_file():
        reason = f"no .claude/settings.json in {home}"
        return {**base, "state": "not tested", "reason": reason, "not_tested": []}
    settings = (home / ".claude/settings.json").resolve()
    git = ["git", "-C", settings.parent, "log", "-1", "--format=%H"]
    base["version"] = run(git, check=False).stdout.strip()
    folder = work / "guards-host"
    folder.mkdir()
    return _ask(base, home, folder, [], log)


def _ask(base, home, folder, prefix, log):
    """Ask all guards that ``home`` registers. ``folder`` takes everything written."""
    cases, answered = folder / "cases.json", folder / "answers.json"
    cases.write_text(json.dumps(yaml.safe_load((HERE / "guards.yaml").read_text())))
    program = folder / "ask_guards.py"
    shutil.copyfile(HERE / "_ask_guards.py", program)
    # Without an image: this Python. A machine may have no python3 in the system folders.
    python = "python3" if prefix else sys.executable
    command = [*prefix, python, program, home, cases, answered, folder]
    try:
        run(command, log=log, cwd=folder, timeout=900)
        answers = json.loads(answered.read_text())
    except (CouldNotRun, OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {**base, "state": "could not run", "reason": str(error)[-1500:]}
    result = {**base, **judge_answers(answers)}
    counts = result["counts"]
    state = "failed" if counts["failed"] else "passed"
    result["state"] = state if counts["failed"] + counts["passed"] else "not tested"
    result["guards"] = answers
    return result
