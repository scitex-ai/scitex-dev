"""Collect one installed package for the reader. Runs with the Python of its environment.

Usage: python _collect.py DISTRIBUTION MODULE OUT

Writes OUT/skills, OUT/src, OUT/cli (one `--help` text per command), OUT/package.txt and
OUT/collected.json: version, number of files, and what could not be collected.
"""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

COMMAND = re.compile(r"^  ([a-z][a-z0-9-]+)(?:  |$)")
SOURCE = {".py", ".yaml", ".yml", ".toml", ".json", ".sh"}
HEAVY = shutil.ignore_patterns("__pycache__", "static", "templates", "node_modules")
DEPTH = 2  # program, group, command


def save_helps(program, out, problems, words=()):
    """Save `--help` of a command and of the commands that it lists."""
    name = "-".join([Path(program).name, *words])
    try:
        done = subprocess.run(
            [program, *words, "--help"],
            capture_output=True,
            text=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        problems.append(f"no answer in 120 s: {name} --help")
        return
    if done.returncode:
        if not words:
            problems.append(f"exit {done.returncode}: {name} --help")
        return
    (out / f"{name}.txt").write_text(done.stdout)
    if len(words) == DEPTH:
        return
    if not re.search(r"^Commands|^\w[\w &]*:$", done.stdout, re.M):
        return
    listed = re.split(r"^Options:.*?(?=^\S)", done.stdout, flags=re.M | re.S)
    for line in "\n".join(listed).splitlines():
        found = COMMAND.match(line)
        if found and found.group(1) not in words:
            save_helps(program, out, problems, (*words, found.group(1)))


def main():
    name, module, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    dist, problems = distribution(name), []
    root = Path(importlib.util.find_spec(module).origin).parent
    out.mkdir(parents=True)

    def leave_out(folder, names):
        # Only the pages at the top; a code folder may have the same name.
        pages = {"_skills"} if Path(folder) == root else set()
        files = {
            n
            for n in names
            if Path(n).suffix not in SOURCE and (Path(folder) / n).is_file()
        }
        return pages | files | HEAVY(folder, names)

    shutil.copytree(root, out / "src", ignore=leave_out)
    if (root / "_skills").is_dir():
        shutil.copytree(root / "_skills", out / "skills")
    else:
        (out / "skills").mkdir()
    (out / "cli").mkdir()
    for entry in dist.entry_points:
        program = Path(sys.executable).parent / entry.name
        if entry.group != "console_scripts" or "mcp" in entry.name:
            continue
        if program.is_file():
            save_helps(str(program), out / "cli", problems)
    (out / "package.txt").write_text(f"{name} {dist.version}\n")
    files = {
        part: sum(p.is_file() for p in (out / part).rglob("*"))
        for part in ("skills", "src", "cli")
    }
    pages = len(list((out / "skills").rglob("*.md")))
    found = {"version": dist.version, "pages": pages, "files": files}
    text = json.dumps({**found, "problems": problems}, indent=1)
    (out / "collected.json").write_text(text + "\n")


if __name__ == "__main__":
    main()
