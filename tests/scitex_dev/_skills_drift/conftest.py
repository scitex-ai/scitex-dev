"""A real small package, installed in an environment of its own, and a stand-in for sac."""

from __future__ import annotations

import stat
import sys
import venv
from pathlib import Path

import click
import pytest

COMMANDS = """
import os
import click

@click.group()
def cli():
    "Tiny."

@cli.command()
@click.option("--size", type=int, help="How large.")
@click.option("--fast", is_flag=True)
def grow(size, fast):
    "Grow."

@cli.command(hidden=True)
def secretly():
    "Still works."

def main():
    cli()

def become():
    os.execvp("true", ["true"])

def serve():
    "Ignores --help, like some real servers."
    while True:
        pass
"""
PAGES = {
    "SKILL.md": "---\nname: tinypkg\n---\n# tinypkg\n\nGrows things. See [02](02_quick-start.md).\n",
    "02_quick-start.md": (
        "---\ntags: [x]\n---\n# Quick Start\n\n```python\nimport tinypkg\n"
        "# TODO: smallest useful example\n```\n"
    ),
    "03_python-api.md": (
        "# Python API\n\n```python\nfrom tinypkg import TODO\n```\n\n"
        "## TODO(arg1) -> ReturnType\n\nTODO: example.\n"
    ),
    "04_right.md": (
        "# Commands\n\nRun `tinypkg grow --size 3 --fast` or `tinypkg <COMMAND>`.\n\n"
        "```bash\n$ tinypkg grow --size=3  # three\ntinypkg secretly | cat --nothing\n```\n\n"
        "```python\nfrom tinypkg import make\nfrom tinypkg._cli import cli\nimport other\n```\n"
    ),
    "05_wrong.md": (
        "# Commands\n\nRun `tinypkg shrink` to shrink.\n\nOr `tinypkg shrink` again.\n\n"
        "```bash\ntinypkg grow \\\n  --speed 3\n```\n\n"
        "```python\nfrom tinypkg import (\n    make,\n    mak,\n)\nimport tinypkg.nothing\n```\n"
    ),
    "06_history.md": "# History\n\nThe command `tinypkg old-grow` was removed in 1.0.\n",
    "07_denial.md": "# Limits\n\nThere is no `tinypkg shrink` command.\n",
}


def write_package(site, pages=PAGES):
    root = site / "tinypkg"
    (root / "_skills/tinypkg").mkdir(parents=True)
    (root / "sub/_skills").mkdir(parents=True)
    (root / "sub/_skills/code.py").write_text("X = 1\n")
    (root / "more/_skills/tinypkg-more").mkdir(parents=True)
    (root / "more/_skills/tinypkg-more/SKILL.md").write_text("# More\n\nMore things.\n")
    (root / "__init__.py").write_text("def make():\n    return 1\n")
    (root / "_cli.py").write_text(COMMANDS)
    for name, text in pages.items():
        (root / "_skills/tinypkg" / name).write_text(text)
    info = site / "tinypkg-1.2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: tinypkg\nVersion: 1.2.0\n"
    )
    (info / "entry_points.txt").write_text(
        "[console_scripts]\ntinypkg = tinypkg._cli:main\n"
        "tinypkg-shell = tinypkg._cli:become\ntinypkg-server = tinypkg._cli:serve\n"
        "[scitex_dev.skills]\ntinypkg = tinypkg\ntinypkg-more = tinypkg.more\n"
    )


def write_program(file, text):
    file.write_text(text)
    file.chmod(file.stat().st_mode | stat.S_IXUSR)
    return file


def build_environment(folder):
    """The Python of an environment that holds tinypkg 1.2.0 (and sees our click)."""
    venv.create(folder, symlinks=True)
    site = next(folder.glob("lib/python*/site-packages"))
    (site / "click.pth").write_text(f"{Path(click.__file__).parents[1]}\n")
    write_package(site)
    python = folder / "bin/python"
    for name, function in {"tinypkg": "main", "tinypkg-server": "serve"}.items():
        write_program(
            folder / "bin" / name,
            f"#!{python}\nfrom tinypkg._cli import {function}\n{function}()\n",
        )
    return python


@pytest.fixture(scope="session")
def tiny_python(tmp_path_factory):
    """One environment for all tests; they only read it."""
    return build_environment(tmp_path_factory.mktemp("tiny") / "venv")


@pytest.fixture
def sac(tmp_path):
    """Make an executable that answers like `sac sandbox exec-agent`.

    ``findings`` is the text of findings.json, ``code`` the exit status.
    """

    def make(findings="[]", code=0):
        program = f"""#!{sys.executable}
import json, sys
from pathlib import Path
words = sys.argv[1:]
assert words[:2] == ["sandbox", "exec-agent"]
if "--help" in words:
    print("Usage: sac sandbox exec-agent NAME --expect FILE")
    sys.exit(0)
if {code}:
    print(json.dumps({{"reason": "no account"}}))
    sys.exit({code})
out = Path(words[words.index("--out") + 1])
assert Path(words[words.index("--input") + 1], "package.txt").is_file()
(out / "outputs").mkdir(parents=True)
(out / "outputs/findings.json").write_text({findings!r})
(out / "outputs/notes.md").write_text("Read: all pages.\\n")
print(json.dumps({{"status": "finished", "usage": {{"turns": 3}}}}))
"""
        return str(write_program(tmp_path / "sac", program))

    return make
