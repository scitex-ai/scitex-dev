#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Name the pull requests that a shell command would merge.

Read by ``require_mergeable_verdict.sh``: ``scitex-dev ci verify`` needs a
number and a repository, and never infers them from the working directory. So
they have to stand in the command itself.

Standard library only, and run by its path: the interpreter that a hook finds
need not have scitex-dev installed.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

UNREADABLE_PAYLOAD = 3
_SEPARATORS = ";&|()\n"
_SHELLS = {"bash", "sh", "zsh", "ssh", "eval"}
_REPO = re.compile(r"[\w.-]+/[\w.-]+")
_PR_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?")
_API_MERGE = re.compile(r"(?:https://api\.github\.com)?/?repos/(.+)/pulls/([^/]+)/merge")
_MENTION = re.compile(r"\bgh\s+pr\s+merge\b|/pulls/[^/\s]+/merge\b")
_WITH_VALUE = {
    "pr": {
        "-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
        "-A", "--author-email", "--match-head-commit",
    },
    "api": {
        "-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header",
        "-q", "--jq", "-t", "--template", "--input", "--hostname", "--cache",
        "-p", "--preview",
    },
}  # fmt: skip

Target = tuple[str, str]


def merge_targets(command: str) -> list[Target]:
    """Every ``(repository, number)`` that ``command`` would merge.

    A merge whose repository or number does not stand there literally is
    ``("", reason)``: the caller must not take it for "no merge".
    """
    try:
        segments = _segments(command)
    except ValueError:
        if _MENTION.search(command):
            return [("", "the shell quoting around it could not be read")]
        return []
    found: list[Target] = []
    for words in segments:
        nested = bool(_SHELLS & {word.rsplit("/", 1)[-1] for word in words})
        for word in words:
            if word != command and (nested or "$(" in word or "`" in word):
                if " " in word:
                    found += merge_targets(word.replace("`", "\n"))
        for at, word in enumerate(words):
            if word.rsplit("/", 1)[-1] == "gh":
                target = _of_gh(words[at + 1 :])
                if target:
                    found.append(target)
                break
    return found


def _segments(command: str) -> list[list[str]]:
    """The words of each simple command."""
    lexer = shlex.shlex(
        _without_comments(command.replace("\\\n", " ")),
        posix=True,
        punctuation_chars=_SEPARATORS,
    )
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    segments: list[list[str]] = [[]]
    for word in lexer:
        if word and set(word) <= set(_SEPARATORS):
            segments.append([])
        else:
            segments[-1].append(word)
    return segments


def _without_comments(command: str) -> str:
    """``shlex`` would take the apostrophe of a comment for a quote."""
    kept: list[str] = []
    quote = ""
    at = 0
    while at < len(command):
        char = command[at]
        if char == "\\" and quote != "'":
            kept.append(command[at : at + 2])
            at += 2
            continue
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "#" and (at == 0 or command[at - 1] in " \t" + _SEPARATORS):
            end = command.find("\n", at)
            at = len(command) if end < 0 else end
            continue
        kept.append(char)
        at += 1
    return "".join(kept)


def _of_gh(words: list[str]) -> Target | None:
    """The target of one ``gh`` call, or None when it merges nothing."""
    group = next((word for word in words if word in _WITH_VALUE), "")
    if not group:
        return None
    plain, options = _split(words, _WITH_VALUE[group])
    if group == "api":
        method = options.get("-X", options.get("--method", "GET"))
        match = next(filter(None, map(_API_MERGE.fullmatch, plain)), None)
        if match is None or method.upper() != "PUT":
            return None
        return _checked(match[1], match[2])
    if plain[:2] != ["pr", "merge"]:
        return None
    if {"--help", "-h", "--disable-auto"} & options.keys():
        return None
    number = plain[2] if len(plain) > 2 else ""
    url = _PR_URL.fullmatch(number)
    if url:
        return url[1], url[2]
    return _checked(options.get("-R", options.get("--repo", "")), number)


def _split(words: list[str], with_value: set[str]) -> tuple[list[str], dict[str, str]]:
    """Plain words and options, with ``--x=v``, ``--x v``, ``-x v`` and ``-xv``."""
    plain: list[str] = []
    options: dict[str, str] = {}
    rest = iter(words)
    for word in rest:
        name, equals, value = word.partition("=")
        if not word.startswith("-"):
            plain.append(word)
        elif word in with_value:
            options[word] = next(rest, "")
        elif word.startswith("--") and equals:
            options[name] = value
        elif not word.startswith("--") and word[:2] in with_value:
            options[word[:2]] = word[2:].removeprefix("=")
        else:
            options[word] = ""
    return plain, options


def _checked(repo: str, number: str) -> Target:
    if not number.isdigit():
        return "", f"the pull request is not a literal number ({number or 'none given'})"
    if not _REPO.fullmatch(repo):
        return "", f"the repository is not a literal owner/repo ({repo or 'none given'})"
    return repo, number


def main() -> int:
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
    except (ValueError, KeyError, TypeError):
        return UNREADABLE_PAYLOAD
    if not isinstance(command, str) or not command:
        return UNREADABLE_PAYLOAD
    for repo, number in dict.fromkeys(merge_targets(command)):
        sys.stdout.write(f"{repo or '?'}\t{number}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
