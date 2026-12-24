"""The skill pages name commands and options of ``scitex-dev`` that exist."""

import re
from pathlib import Path

import click
import pytest

import scitex_dev
from scitex_dev._cli import main

ROOT = Path(scitex_dev.__file__).parent / "_skills"
PAGES = sorted(ROOT.rglob("*.md"))

#: What the pages call planned, or name in order to say that it is gone.
NOT_THERE = {
    "ci feedback",
    "ecosystem audit-http",
    "ecosystem sync-general",
    "ecosystem audit-project --data",
    "ecosystem audit-project --hypotheses",
    "readme",
    "test",
}

FENCE = re.compile(r"^ *(`{3,})([^\n`]*)\n(.*?)^ *\1`*[ \t]*$", re.M | re.S)
COMMENT = re.compile(r"(?:^|\s)#.*")
SPAN = re.compile(r"(?<!`)`([^`]+)`(?!`)")
CALL = re.compile(r"(?<![\w./~-])(?:scitex-dev|scitex dev|python3? -m scitex_dev)\s+")
#: The end of a command: a shell operator, a redirection, a quote.
END = re.compile(r"\s(?:\||&&|;|>|2>|--(?=\s|$))|[|;)&'\"\n`]")
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")


def _code(text):
    """The lines of the code blocks, without Python, and the `code` spans."""
    text = text.replace("\\\n", " ")
    for match in FENCE.finditer(text):
        if match[2].strip() != "python":
            yield from (COMMENT.sub("", line) for line in match[3].splitlines())
    yield from SPAN.findall(FENCE.sub("", text))


def _commands(text):
    """The words after ``scitex-dev`` for every call in the code of a page."""
    for code in _code(text):
        while match := CALL.search(code):
            command, *rest = END.split(code[match.end() :], maxsplit=1)
            yield command.split()
            code = rest[0] if rest else ""


def _options(command):
    return {o for p in command.params for o in (*p.opts, *p.secondary_opts)}


def _known_option(command, word):
    names = _options(command) | {"-h", "--help"}
    letters = set(re.fullmatch(r"-(\w+)|.*", word)[1] or "-")
    return word in names or all(f"-{x}" in names for x in letters)


def _unknown(words):
    """The part of a command line that scitex-dev does not know, or None."""
    command, path = main, []
    for word in words:
        word = word.partition("=")[0].rstrip(",.:")
        if word.startswith("-"):
            if not _known_option(command, word):
                return " ".join([*path, word])
        elif isinstance(command, click.Group):
            if not NAME.fullmatch(word):
                return None  # a placeholder such as <command> or a list a|b
            path.append(word)
            command = command.get_command(click.Context(command), word)
            if command is None:
                return " ".join(path)
            if command.context_settings.get("ignore_unknown_options"):
                # An old name that hands everything to `dev <name>`.
                command = main.commands["dev"].commands.get(word, command)
                if not isinstance(command, click.Group):
                    return None
    return None


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_commands_on_the_page_exist(page):
    # Arrange
    commands = list(_commands(page.read_text("utf-8")))
    # Act
    wrong = {_unknown(words) for words in commands} - NOT_THERE - {None}
    # Assert
    assert wrong == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("`scitex-dev ecosystem sync-local`", "ecosystem sync-local"),
        ("`scitex-dev ecosystem sync --confirm`", "ecosystem sync --confirm"),
        ("```bash\nx=$(scitex dev lint a.py)\n```\n", "lint"),
        ("```bash\nscitex-dev skills \\\n  install --nope\n```\n", "skills install --nope"),
        ("`scitex-dev ci verify 5 --repo a/b`", None),
        ("`scitex-dev ecosystem <command>`", None),
    ],
)
def test_an_unknown_command_is_noticed(text, expected):
    # Arrange
    words = next(_commands(text))
    # Act
    unknown = _unknown(words)
    # Assert
    assert unknown == expected
