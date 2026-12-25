"""Collect one installed package for the reader. Runs with the Python of its environment.

Usage: python _collect.py DISTRIBUTION MODULE OUT

Writes OUT/skills, OUT/src, OUT/cli (one `--help` text per command), OUT/package.txt and
OUT/collected.json: version, number of files, and what could not be collected.
"""

import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

COMMAND = re.compile(r"^  ([a-z][a-z0-9-]+)(?:  |$)")
SOURCE = {".py", ".yaml", ".yml", ".toml", ".json", ".sh"}
HEAVY = shutil.ignore_patterns("__pycache__", "static", "templates", "node_modules")
DEPTH = 2  # program, group, command
# Such a program may ignore --help and start its service.
SERVICE = re.compile(r"mcp|server|daemon")
SECONDS = 120


def save_helps(program, out, problems, words=()):
    """Save `--help` of a command and of the commands that it lists."""
    name = "-".join([Path(program).name, *words])
    started = subprocess.Popen(
        [program, *words, "--help"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        start_new_session=True,
    )
    try:
        text, _ = started.communicate(timeout=SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(started.pid, signal.SIGKILL)  # with everything that it started
        started.communicate()
        problems.append(f"no answer in {SECONDS} s: {name} --help")
        return
    if started.returncode:
        if not words:
            problems.append(f"exit {started.returncode}: {name} --help")
        return
    (out / f"{name}.txt").write_text(text)
    if len(words) == DEPTH:
        return
    if not re.search(r"^Commands|^\w[\w &]*:$", text, re.M):
        return
    listed = re.split(r"^Options:.*?(?=^\S)", text, flags=re.M | re.S)
    for line in "\n".join(listed).splitlines():
        found = COMMAND.match(line)
        if found and found.group(1) not in words:
            save_helps(program, out, problems, (*words, found.group(1)))


def main():
    name, module, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    dist, problems = distribution(name), []
    root = Path(importlib.util.find_spec(module).origin).parent
    out.mkdir(parents=True)
    # A subpackage can bring pages too; it is then registered as a provider.
    registered = [e.module for e in dist.entry_points if e.group == "scitex_dev.skills"]
    folders = [root, *(root.parent.joinpath(*name.split(".")) for name in registered)]
    shown = {folder / "_skills" for folder in folders}

    def leave_out(folder, names):
        # Only the folders with pages; a code folder may have the same name.
        pages = {"_skills"} if Path(folder) / "_skills" in shown else set()
        files = {
            n
            for n in names
            if Path(n).suffix not in SOURCE and (Path(folder) / n).is_file()
        }
        return pages | files | HEAVY(folder, names)

    shutil.copytree(root, out / "src", ignore=leave_out)
    (out / "skills").mkdir()
    for pages in filter(Path.is_dir, sorted(shown)):
        shutil.copytree(pages, out / "skills", dirs_exist_ok=True)
    (out / "cli").mkdir()
    for entry in dist.entry_points:
        program = Path(sys.executable).parent / entry.name
        if entry.group != "console_scripts" or not program.is_file():
            continue
        if SERVICE.search(entry.name):
            problems.append(f"not started, its name says that it is a service: {entry.name}")
        else:
            save_helps(str(program), out / "cli", problems)
    (out / "package.txt").write_text(f"{name} {dist.version}\n")
    files = {
        part: sum(p.is_file() for p in (out / part).rglob("*"))
        for part in ("skills", "src", "cli")
    }
    pages = len(list((out / "skills").rglob("*.md")))
    found = {"version": dist.version, "pages": pages, "files": files}
    report = json.dumps({**found, "problems": problems}, indent=1)
    (out / "collected.json").write_text(report + "\n")


if __name__ == "__main__":
    main()
