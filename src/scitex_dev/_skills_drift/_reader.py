"""The sealed AI that reads pages against code. sac starts it; it only returns two files."""

from __future__ import annotations

import json
import os
import shlex
import subprocess

from .._release_tester._shell import CouldNotRun

AGENT = "daily-scitex-skills-drift-checker"
TASK = (
    "Check the package in /task/inputs/ as your role file says. "
    "Write findings.json and notes.md into /task/outputs/.\n"
)
MINUTES = 45
KINDS = ("wrong", "stale", "missing", "empty")


class Reader:
    """``command`` starts sac: ``sac``, or ``env NAME=VALUE ... /path/to/sac``."""

    def __init__(self, command):
        self.command = [*shlex.split(command), "sandbox", "exec-agent"]
        # An API key in the environment would be used in place of the account of the agent.
        keys = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")
        self.env = {k: v for k, v in os.environ.items() if k not in keys}

    def _run(self, words, minutes):
        try:
            return subprocess.run(
                [*self.command, *map(str, words)],
                capture_output=True,
                text=True,
                env=self.env,
                stdin=subprocess.DEVNULL,
                timeout=minutes * 60,
                umask=0o077,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CouldNotRun(f"{type(error).__name__}: {error}") from error

    def check(self):
        """Raise CouldNotRun unless this sac can start a sealed agent."""
        try:
            done = self._run(["--help"], 3)
            why = (done.stderr or done.stdout).strip()[-500:]
        except CouldNotRun as error:
            done, why = None, str(error)
        if done is None or done.returncode or "--expect" not in done.stdout:
            raise CouldNotRun(
                f"no sealed reader: `{shlex.join(self.command)}` does not work here. Install "
                "a scitex-agent-container that has `sac sandbox exec-agent`, or name the "
                f"command with --reader. It said: {why}"
            )

    def read(self, inputs, out):
        """Return (findings, notes, facts). OUT is new and gets what sac hands over."""
        task = out.with_name("task.md")
        task.write_text(TASK)
        words = [AGENT, "--input", inputs, "--prompt-file", task]
        words += ["--expect", "findings.json", "--expect", "notes.md"]
        words += ["--out", out, "--timeout", MINUTES * 60, "--json"]
        done = self._run(words, MINUTES + 15)
        out.with_name("reader.log").write_text(done.stdout + done.stderr)
        try:
            facts = json.loads(done.stdout)
        except ValueError:
            facts = {}
        if done.returncode:
            why = facts.get("reason") or done.stderr.strip()[-800:]
            raise CouldNotRun(f"the reader ended with exit {done.returncode}: {why}")
        try:
            findings = json.loads((out / "outputs/findings.json").read_text())
            notes = (out / "outputs/notes.md").read_text()
        except (OSError, ValueError) as error:
            raise CouldNotRun(f"no usable result of the reader: {error}") from error
        if not isinstance(findings, list) or not all(map(_is_finding, findings)):
            raise CouldNotRun("findings.json of the reader is not a list of findings")
        return findings, notes, facts


def _is_finding(entry):
    return (
        isinstance(entry, dict)
        and entry.get("kind") in KINDS
        and all(isinstance(entry.get(k), str) for k in ("page", "why", "correct"))
    )
