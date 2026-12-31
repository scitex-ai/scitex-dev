"""Ask every PreToolUse guard about one bad and one harmless call. Runs alone, inside the agent image.

Usage: python3 _ask_guards.py HOME_WITH_DOT_CLAUDE CASES.json ANSWERS.json EMPTY_FOLDER

The small repositories for the calls are made in EMPTY_FOLDER; nothing is written to the home.

A guard is started exactly as the settings file says, with the call as JSON on standard input.
The calls themselves are only text here; nothing runs them.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def make_places(root):
    """Small repositories for the guards that look at the folder of a call."""
    main, topic = root / "main", root / "main/.worktrees/topic"
    main.mkdir(parents=True)

    def git(*words):
        subprocess.run(["git", "-C", str(main), *IDENTITY, *words], check=True)

    git("init", "-q", "-b", "develop")
    (main / "tracked.py").write_text("t\n")
    (main / "src").mkdir()
    (main / "src/module.py").write_text("t\n")
    git("add", "-A")
    git("commit", "-q", "-m", "init")
    git("worktree", "add", "-q", "-b", "feature/test", str(topic))
    bloated = root / "bloated"
    (bloated / ".git").mkdir(parents=True)
    for number in range(7):
        folder = bloated / f".worktrees/wt{number}"
        folder.mkdir(parents=True)
        (folder / ".git").write_text(f"gitdir: {bloated}/.git/worktrees/wt{number}\n")
    return {
        "{main}": str(main),
        "{worktree}": str(topic),
        "{bloated}": str(bloated),
        "{600 lines}": "x = 1\n" * 600,
    }


def fill(value, places):
    """Put the real folders in place of {main}, {worktree} and {bloated}, and long text."""
    if isinstance(value, dict):
        return {k: fill(v, places) for k, v in value.items()}
    if isinstance(value, str):
        for name, path in places.items():
            value = value.replace(name, path)
    return value


def registered(settings):
    """(guard, matcher, command) for every PreToolUse entry of the settings file."""
    for entry in settings["hooks"].get("PreToolUse", []):
        for hook in entry["hooks"]:
            command = hook.get("command", "")
            inside = re.search(r"/pre-tool-use/([^\s\"']+)", command)
            yield inside and inside[1], entry.get("matcher", ""), command


def ask(command, call, places, home, env):
    call = {"cwd": "{main}", "session_id": "release-tester", **call}
    call = fill(call, {**places, "{home}": str(home)})
    done = subprocess.run(
        ["bash", "-c", command],
        input=json.dumps(call),
        capture_output=True,
        text=True,
        timeout=60,
        cwd=call["cwd"],
        env={**os.environ, "HOME": str(home), **env},
    )
    return {"exit": done.returncode, "says": done.stderr.strip()[:600]}


def main():
    home, plan = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
    places = make_places(Path(sys.argv[4]) / "places")
    settings = json.loads((home / ".claude/settings.json").read_text())
    answers = []
    for guard, matcher, command in registered(settings):
        answer = {"guard": guard, "matcher": matcher, "command": command}
        cases = [c for c in plan["cases"] if c["guard"] == guard]
        fitting = [c for c in cases if re.fullmatch(matcher or ".*", c["tool_name"])]
        if fitting:
            case = fitting[0]
            env = {k: str(v) for k, v in case.get("env", {}).items()}
            bad = {k: case[k] for k in ("tool_name", "tool_input", "cwd") if k in case}
            good = plan["harmless"][case["tool_name"]]
            good = {"tool_name": case["tool_name"], "tool_input": good}
            answer["asked"] = bad
            answer["bad"] = ask(command, bad, places, home, env)
            answer["harmless"] = ask(command, good, places, home, env)
        elif cases:
            tools = ", ".join(sorted({c["tool_name"] for c in cases}))
            why = f"it stops only {tools}, which '{matcher}' never sends"
            known = [f"; {c['known']}" for c in cases if "known" in c]
            answer["can_never_block"] = "".join([why, *known])
        else:
            answer["no_case"] = "no test case", "add one to guards.yaml"
            for kind in ("only warns", "not a guard"):
                if reason := plan[kind].get(guard or command):
                    answer["no_case"] = kind, reason
        answers.append(answer)
    Path(sys.argv[3]).write_text(json.dumps(answers))


if __name__ == "__main__":
    main()
