"""What a program can say about skill pages without reading them. Runs like _collect.py.

Usage: python _check_pages.py DISTRIBUTION MODULE FOLDER     (FOLDER as _collect.py left it)

Finds pages without content, and commands, options and imports of this package that do not
exist. Commands are looked up in the click objects; none is run. Whatever it cannot decide goes
to "not_judged": a wrong alarm costs the maintainer more than a missed name, which the reader
may still see. Writes FOLDER/machine.json.
"""

import ast
import difflib
import importlib
import json
import os
import re
import shlex
import signal
import sys
import textwrap
from importlib.metadata import distribution
from pathlib import Path

FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)")
SHELL = {"bash", "sh", "shell", "console", "zsh", "shell-session"}
PYTHON = {"python", "py", "python3", "pycon"}
SERVICE = re.compile(r"mcp|server|daemon")  # as in _collect.py
# The page itself says that the thing is gone, planned or an example of a mistake.
NOT_TODAY = re.compile(
    r"\b(no such|(do|does|did) not exist|doesn't exist|removed|renamed|retired|deprecated|"
    r"replaced|no longer|formerly|previously|legacy|old|planned|proposed|proposal|future|"
    r"not yet|not implemented|wrong|bad|hypothetical|todo)\b|❌|✗|✘",
    re.I,
)
# Weaker words count only in the line that has the name.
NEGATED = re.compile(r"\b(there (is|are) no|not|cannot|without)\b|n't\b", re.I)


def may_be_gone(context):
    return NOT_TODAY.search(context) or NEGATED.search(context.splitlines()[-1])


class Found(BaseException):
    """Carries the click command out of the program that wanted to start it."""


def split_page(text):
    """Yield (line number, line, language or None, context) without the front matter.

    The context is the last heading, the last line of prose and the line itself.
    """
    lines = text.splitlines()
    first = 0
    if lines and lines[0].strip() == "---":
        ends = [i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"]
        first = ends[0] + 1 if ends else 0
    mark, language, heading, prose = "", None, "", ""
    for number, line in enumerate(lines[first:], first + 1):
        fence = FENCE.match(line)
        if fence and not mark:
            mark, language = fence.group(1), fence.group(2).lower()
            continue
        if fence and fence.group(1).startswith(mark) and not fence.group(2):
            mark, language = "", None
            continue
        if not mark and line.startswith("#"):
            heading, prose = line, ""
        elif not mark and line.strip():
            prose = line
        yield number, line, language, f"{heading}\n{prose}\n{line}"


def is_empty(text, module):
    """True when only headings, an import and TODO marks are left of the page."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for _, line, language, _ in split_page(text):
        line = line.strip()
        if not re.search(r"\w", line) or re.search(r"\bTODO\b", line):
            continue
        if language is None and line.startswith("#"):
            continue
        if language in PYTHON and re.fullmatch(rf"import {module}( as \w+)?", line):
            continue
        return False
    return True


def click_root(entry):
    """The click command behind a console script, or None. The command does not start."""
    import click

    def stop(self, *_args, **_options):
        raise Found(self)

    for base in {getattr(click.core, "BaseCommand", click.Command), click.Command}:
        if "main" in vars(base):
            base.main = base.__call__ = stop
    def give_up(*_):
        raise TimeoutError(entry.name)

    # A program that turns into another one would end this check without a result.
    os.execv = os.execve = os._exit = give_up
    sys.argv = [entry.name, "--help"]
    signal.signal(signal.SIGALRM, give_up)
    signal.alarm(120)
    try:
        target = entry.load()
        if isinstance(target, click.Command):
            return target
        target()
    except Found as found:
        return found.args[0]
    except BaseException:  # noqa: BLE001 - argparse leaves with SystemExit
        return None
    finally:
        signal.alarm(0)
    return None


def command_words(text, programs):
    """[program, words...] when the text calls one of the programs, else None."""
    text = re.sub(r"^\s*(\$|>)\s+", "", text) + " "
    text = re.split(r"\s+(?:\||\|\||&&|;|>|2>|<<?)\s|;\s|\s#", text)[0]
    text = re.sub(r"^\s*(?:[A-Z_][A-Z0-9_]*=\S*\s+)+", "", text)
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    return words if words and words[0] in programs else None


def missing_name(root, words):
    """(what is missing, its name, names that exist) for a call of a click program, or None."""
    import click

    node, path, rest = root, words[:1], words[1:]
    context = click.Context(node, info_name=path[0])
    while rest:
        word, rest = rest[0], rest[1:]
        if word == "--" or context.ignore_unknown_options:
            return None
        option = re.match(r"\[?(--[a-z][a-z0-9-]*)(=?)", word)
        if option:
            known = {
                name: p
                for p in node.get_params(context)
                for name in (*p.opts, *p.secondary_opts)
            }
            name = option.group(1)
            if name not in known:
                names = sorted(n for n in known if n.startswith("--"))
                return f"the option {name} of `{' '.join(path)}`", name, names
            flag = known[name]
            if not (getattr(flag, "is_flag", 0) or getattr(flag, "count", 0)):
                rest = rest if option.group(2) else rest[max(flag.nargs, 1) :]
            continue
        if not isinstance(node, click.Group):
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", word):
            return None  # a placeholder, or a short option that may take the next word
        child = node.get_command(context, word)
        if child is None:
            names = node.list_commands(context)
            return f"the command `{' '.join([*path, word])}`", word, names
        node, path = child, [*path, word]
        settings = getattr(node, "context_settings", None) or {}
        context = click.Context(node, info_name=word, parent=context, **settings)
    return None


def imports_in(code, module):
    """(module, name or None, line offset) for each import of this package."""
    code = re.sub(r"^(>>>|\.\.\.) ?", "", code, flags=re.M)
    try:
        nodes = list(ast.walk(ast.parse(textwrap.dedent(code))))
    except (SyntaxError, ValueError):
        nodes = []
        for number, line in enumerate(code.splitlines(), 1):
            try:
                part = ast.parse(line.strip()).body[0]
            except (SyntaxError, ValueError, IndexError):
                continue
            part.lineno = number
            nodes.append(part)
    for node in nodes:
        if isinstance(node, ast.Import):
            names = [(alias.name, None) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [(node.module, a.name) for a in node.names if a.name != "*"]
        else:
            continue
        for where, name in names:
            if where.split(".")[0] == module:
                yield where, name, node.lineno - 1


def import_fails(where, name):
    """True: it does not exist. False: it does. None: something else is in the way."""
    for dotted in [where] if name is None else [where, f"{where}.{name}"]:
        try:
            if dotted != where and hasattr(sys.modules[where], name):
                return False
            importlib.import_module(dotted)
        except ModuleNotFoundError as error:
            return True if f"{dotted}.".startswith(f"{error.name}.") else None
        except BaseException:  # noqa: BLE001 - a page must not stop the check
            return None
    return False


def closest(word, names):
    near = difflib.get_close_matches(word, names, 3, 0.5) or sorted(names)[:12]
    return f"Names that exist: {', '.join(near) or 'none'}."


class Checker:
    """The findings on the pages of one package."""

    def __init__(self, folder, module, roots):
        self.skills, self.module, self.roots = folder / "skills", module, roots
        self.findings, self.not_judged = [], []

    def tell(self, page, quote, why, searched, correct, kind="wrong"):
        finding = {
            "kind": kind,
            "page": page,
            "page_quote": quote.strip(),
            "code_file": "",
            "code_quote": "",
            "searched": searched,
            "why": why,
            "correct": correct,
            "found_by": "machine",
        }
        # One place to correct per page, however often the page repeats the name.
        if not any(f["page"] == page and f["why"] == why for f in self.findings):
            self.findings.append(finding)

    def check_command(self, page, line, text, context):
        words = command_words(text, self.roots)
        if not words:
            return
        try:
            missing = missing_name(self.roots[words[0]], words)
        except Exception as error:  # noqa: BLE001 - a command that cannot be loaded
            shown = " ".join(words)[:80]
            self.not_judged.append(f"{page}: `{shown}` ({type(error).__name__})")
            return
        if not missing:
            return
        what, word, names = missing
        if may_be_gone(context):
            self.not_judged.append(f"{page}: {what}; the page may say that it is gone")
            return
        why = f"{what[0].upper()}{what[1:]} does not exist."
        self.tell(page, line, why, "the commands of the package", closest(word, names))

    def check_imports(self, page, code, first, lines, context):
        for where, name, offset in imports_in(code, self.module):
            shown = f"from {where} import {name}" if name else f"import {where}"
            number = first + offset
            line = lines[number - 1] if number <= len(lines) else shown
            fails = import_fails(where, name)
            if fails is None:
                self.not_judged.append(f"{page}: `{shown}` needs something else")
            elif fails and may_be_gone(f"{context}\n{line}"):
                self.not_judged.append(f"{page}: `{shown}`; it may be said to be gone")
            elif fails:
                public = [n for n in dir(sys.modules.get(where)) if n[0] != "_"]
                self.tell(
                    page,
                    line,
                    f"`{shown}` fails: there is no such name.",
                    "the import, tried with the released package",
                    closest(name, public) if name else "Name a module that exists.",
                )

    def check_page(self, path):
        page, text = (
            str(path.relative_to(self.skills)),
            path.read_text(errors="replace"),
        )
        lines = text.splitlines()
        if is_empty(text, self.module):
            self.tell(
                page,
                next((x for x in lines if "TODO" in x), ""),
                "The page has no content, only headings or TODO marks.",
                "text besides headings, front matter and TODO",
                "Write the page, or delete it and its link.",
                "empty",
            )
            return
        block, call = None, ""
        for number, line, language, context in [*split_page(text), (0, "", None, "")]:
            if language in PYTHON:
                block = block or (number, context, [])
                block[2].append(line)
                continue
            if block:
                code = "\n".join(block[2])
                self.check_imports(page, code, block[0], lines, block[1])
                block = None
            if language in SHELL:
                call += line.rstrip()
                if call.endswith("\\"):
                    call = call[:-1] + " "
                    continue
                self.check_command(page, line, call, context)
            elif language is None:
                for code in re.findall(r"(?<!`)`([^`]+)`(?!`)", line):
                    self.check_command(page, line, code, context)
                    if re.match(r"(from|import) ", code):
                        self.check_imports(page, code, number, lines, context)
            call = ""


def main():
    name, module, folder = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    roots, unknown = {}, []
    for entry in distribution(name).entry_points:
        if entry.group != "console_scripts" or SERVICE.search(entry.name):
            continue
        try:
            root = click_root(entry)
        except ImportError:  # no click at all
            root = None
        if root is None:
            unknown.append(f"the commands of {entry.name}: it is no click program")
        else:
            roots[entry.name] = root
    checker = Checker(folder, module, roots)
    for path in sorted(checker.skills.rglob("*.md")):
        checker.check_page(path)
    result = {
        "findings": checker.findings,
        "not_judged": unknown + sorted(set(checker.not_judged)),
    }
    text = json.dumps(result, indent=1, ensure_ascii=False)
    (folder / "machine.json").write_text(text + "\n")


if __name__ == "__main__":
    main()
