"""The seam "guards": does every guard of the agents stop what it is there to stop?"""

from __future__ import annotations

import json
import shutil
import subprocess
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
            untested.append(
                {"test": test, "kind": "no blocking case", "reason": answer["no_case"]}
            )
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
    """Result of the seam. ``folder`` holds .claude/ as the agents get it and COMMIT."""
    base = {"id": "guards", "seam": "guards", "package": "dotfiles"}
    if not (folder / ".claude/settings.json").is_file():
        reason = "the guards were not sent along"
        return {**base, "state": "not tested", "reason": reason, "not_tested": []}
    base["version"] = (folder / "COMMIT").read_text().strip()
    home = work / "guards"
    shutil.copytree(folder, home)
    cases, answered = home / "cases.json", home / "answers.json"
    cases.write_text(json.dumps(yaml.safe_load((HERE / "guards.yaml").read_text())))
    program = home / "ask_guards.py"
    shutil.copyfile(HERE / "_ask_guards.py", program)
    command = ["python3", program, home, cases, answered]
    if image.file:  # with the programs and the PATH that agents have
        command = [*image.join(home), *command]
    try:
        run(command, log=log, cwd=home, timeout=900)
        answers = json.loads(answered.read_text())
    except (CouldNotRun, OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {**base, "state": "could not run", "reason": str(error)[-1500:]}
    result = {**base, "in_image": bool(image.file), **judge_answers(answers)}
    counts = result["counts"]
    state = "failed" if counts["failed"] else "passed"
    result["state"] = state if counts["failed"] + counts["passed"] else "not tested"
    result["guards"] = answers
    return result
