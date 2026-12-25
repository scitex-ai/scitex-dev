"""What to report for a file that no rule can look into."""

from __future__ import annotations

import ast
import sys
import warnings
from dataclasses import replace

from ._issue import Issue
from ._rules._unreadable import U001


def problem_in(source: str) -> tuple[int, str]:
    """``(line, reason)`` when ``source`` is not Python, else ``(0, "")``."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.parse(source)
    except SyntaxError as exc:
        return exc.lineno or 1, exc.msg
    except ValueError as exc:
        return 1, str(exc)
    return 0, ""


def not_checked(reason: str, line: int = 1, source_line: str = "") -> Issue:
    """The finding; it names the Python version, which decides what is valid."""
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    rule = replace(U001, message=f"{U001.message} (Python {version}): {reason}")
    return Issue(rule=rule, line=line, col=0, source_line=source_line)


# EOF
