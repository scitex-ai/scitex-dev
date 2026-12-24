"""Check of the rule ``dev.package-rules-before-write``.

Before a Python file of a research project is written, the installed SciTeX
packages' own lint rules run on the text as it would be AFTER the write. Only
errors that the write ADDS are refused: more errors of a rule than before. This
module holds no rule itself: the
rules, their severity and their exceptions all come from ``scitex_dev.linter``
and its plugins.

The project switches the rule on in its ``.scitex/dev/config.yaml``::

    project-type: research
    hooks:
      package-rules-before-write: true

FAILURE POLICY. The dispatcher turns an exception into a refusal. Here that
would stop all work in a project because one package is broken, so everything
is caught: the write passes and one line (``_notices``) says that the check did
not run and why. The linter is imported only when the rule is on, because this
check runs before every write in every project.
"""

from __future__ import annotations

import ast
import os
import re
import signal
import threading
import warnings
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from ._notices import notify

RULE_ID = "dev.package-rules-before-write"
CONFIG_KEY = "package-rules-before-write"
TIME_LIMIT_S = 5.0
MAX_SHOWN = 5
MAX_SUGGESTION_CHARS = 200

_CONFIG_REL = Path(".scitex") / "dev" / "config.yaml"
_QUIET_ENV = "SCITEX_DEV_LINTER_QUIET"

# Hermes: tools/file_tools.py (names, arguments), tools/patch_parser.py (headers).
_HERMES_TOOLS = ("write_file", "patch")
_PATCH_HEADER = re.compile(r"^\*\*\*\s*(?:Update|Add)\s+File:\s*(.+)$", re.MULTILINE)
_PATCH_MOVE = re.compile(r"^\*\*\*\s*Move\s+File:.+?->\s*(.+)$", re.MULTILINE)


class _TimeLimitReached(BaseException):
    """Not an ``Exception``, so that a plugin's own handler does not eat it."""


def check_payload(payload, *, lint=None, time_limit_s=TIME_LIMIT_S, report=None):
    """Return the refusal text (one item) or ``[]``. Never raises.

    ``lint(old, new, path)`` returns ``(old issues, new issues, skipped)`` and
    ``report(line)`` writes one line; both are parameters for the tests.
    """
    report = report or notify
    target = None
    try:
        for target in _targets_of(payload):
            if _is_switched_on(target):
                break
        else:
            return []
        with _time_limit(time_limit_s):
            return _check(payload, target, lint or _lint_both, report)
    except _TimeLimitReached:
        why = f"it took longer than {time_limit_s:g} s"
    # A broken package must not stop every write; the line below says it.
    except (Exception, SystemExit) as exc:  # stx-allow: STX-EH001
        why = f"{type(exc).__name__}: {_one_line(exc)}"
    report(f"{RULE_ID} DID NOT RUN for {target}; the write passes unchecked. {why}")
    return []


def _check(payload, target, lint, report):
    tool, tool_input = payload["tool_name"], payload["tool_input"]
    old = target.read_text(encoding="utf-8") if target.is_file() else None
    if tool in _HERMES_TOOLS:
        new = _text_after_hermes(tool, tool_input, old)
    else:
        new = _text_after(tool, tool_input, old)
    if new is None or new == old:
        return []
    for label, text in (("new", new), ("present", old or "")):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(text)
        except SyntaxError as exc:
            raise ValueError(
                f"the {label} text is not valid Python (line {exc.lineno}: {exc.msg})"
            ) from exc
    old_issues, new_issues, skipped = lint(old, new, target)
    if skipped:
        report(
            f"{RULE_ID}: some package rules did not run for {target}: "
            + "; ".join(_one_line(reason) for reason in skipped)
        )
    more = _more_errors(old_issues, new_issues)
    if not more:
        return []
    return [_refusal(more, _new_errors(more, new_issues, old or ""), target)]


# --- which writes are checked ------------------------------------------------


def _targets_of(payload) -> list[Path]:
    """Absolute paths of the ``.py`` files the call will write."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    if payload.get("tool_name") not in _HERMES_TOOLS:
        names = [tool_input.get("file_path")]
    elif tool_input.get("mode") == "patch":
        text = str(tool_input.get("patch") or "")
        names = _PATCH_HEADER.findall(text) + _PATCH_MOVE.findall(text)
    else:
        names = [tool_input.get("path")]
    cwd = payload.get("cwd")
    folder = Path(cwd if isinstance(cwd, str) else "")
    names = [name.strip() for name in names if isinstance(name, str)]
    return [
        Path(os.path.abspath(folder / os.path.expanduser(name)))
        for name in names
        if name.endswith(".py")
    ]


def _is_switched_on(target: Path) -> bool:
    """Whether the nearest project config says research AND switches this on."""
    # Resolved, because the linter resolves too when it looks for this file.
    for folder in target.resolve().parents:
        config = folder / _CONFIG_REL
        if config.is_file():
            break
    else:
        return False
    text = config.read_text(encoding="utf-8", errors="replace")
    if CONFIG_KEY not in text:
        return False  # the usual case: no YAML parser is loaded
    import yaml

    data = yaml.safe_load(text)
    section = data.get("hooks") if isinstance(data, dict) else None
    value = section.get(CONFIG_KEY) if isinstance(section, dict) else None
    if value is None or value is False:
        return False
    if value is not True:
        raise ValueError(f"hooks.{CONFIG_KEY} in {config} must be true or false")
    types = data.get("project-type") or ()
    return "research" in ([types] if isinstance(types, str) else types)


# --- the text after the write --------------------------------------------------


def _text_after(tool: str, tool_input: dict, old: str | None) -> str | None:
    """The file's text after the tool ran; ``None`` when the tool will refuse."""
    if tool == "Write":
        content = tool_input.get("content")
        return content if isinstance(content, str) else None
    edits = tool_input.get("edits") if tool == "MultiEdit" else [tool_input]
    if not isinstance(edits, list) or not edits:
        return None
    text = old
    for edit in edits:
        text = _apply(edit, text)
        if text is None:
            return None
    return text


def _apply(edit, text: str | None) -> str | None:
    before = edit.get("old_string") if isinstance(edit, dict) else None
    after = edit.get("new_string") if isinstance(edit, dict) else None
    if not isinstance(before, str) or not isinstance(after, str):
        return None
    if not before:  # an empty old text creates the file
        return None if text else after
    count = (text or "").count(before)
    if count == 0 or (count > 1 and edit.get("replace_all") is not True):
        return None
    return text.replace(before, after)


def _text_after_hermes(tool: str, tool_input: dict, old: str | None) -> str | None:
    """Like :func:`_text_after` for the file tools of Hermes.

    Raises where the result cannot be known from the call alone.
    """
    mode = tool_input.get("mode", "replace") if tool == "patch" else None
    if mode == "patch":
        raise ValueError("a Hermes patch of the kind mode='patch' is not read")
    if not os.path.isabs(tool_input["path"].strip()):
        # Hermes starts from the folder of its task, which the call does not name.
        raise ValueError("Hermes gave a relative path, which can mean another folder")
    if tool == "write_file":
        return _text_after("Write", tool_input, old)
    before, after = tool_input.get("old_string"), tool_input.get("new_string")
    if mode != "replace" or not isinstance(before, str) or not before.strip():
        return None
    if old is not None and before not in old:
        raise ValueError(
            "old_string is not in the file; Hermes also takes similar text"
        )
    if "\t" in before and isinstance(after, str) and "\\t" in after:
        raise ValueError("Hermes turns the \\t in new_string into a tab here")
    return _apply(tool_input, old)


# --- lint and compare ------------------------------------------------------------


def _lint_both(old: str | None, new: str, target: Path):
    """Lint both texts with the installed rules and one configuration."""
    with _env(_QUIET_ENV, "1"), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from ..linter._health import skipped_categories
        from ..linter._plugin_loader import LinterPluginError, load_plugins
        from ..linter._research_scope import check_required_capabilities
        from ..linter.checker import lint_source
        from ..linter.config import load_config

        path = str(target)
        config = load_config(start_path=path)
        new_issues = lint_source(new, filepath=path, config=config)
        old_issues = []
        # The present text matters only when there is an error to compare.
        if old and any(i.rule.severity == "error" for i in new_issues):
            old_issues = lint_source(old, filepath=path, config=config)
        skipped = [
            f"`{record['requires']}` cannot be imported"
            if record["kind"] == "requires_gate"
            else record["reason"]
            for record in skipped_categories()
        ]
        try:
            check_required_capabilities(config, load_plugins()["capabilities"])
        except LinterPluginError as exc:
            skipped.append(str(exc))
    return old_issues, new_issues, skipped


def _more_errors(old_issues, new_issues) -> dict[str, tuple[int, int]]:
    """``{rule id: (before, after)}`` of the rules with more errors than before.

    Numbers, not lines: an edit of a line that already has an error is no new
    error, and a file can be repaired step by step.
    """
    before = Counter(i.rule.id for i in old_issues if i.rule.severity == "error")
    after = Counter(i.rule.id for i in new_issues if i.rule.severity == "error")
    return {rid: (before[rid], n) for rid, n in after.items() if n > before[rid]}


def _new_errors(more: dict, new_issues: list, old: str) -> list:
    """The errors to name: those on lines that the old text did not have.

    A second copy of a line is not a new line, so a rule can have fewer such
    errors than it has more; its last ones fill up the number.
    """
    present = {" ".join(line.split()) for line in old.splitlines()}
    named = []
    for rule_id, (before, after) in more.items():
        issues = sorted(
            (
                i
                for i in new_issues
                if i.rule.id == rule_id and i.rule.severity == "error"
            ),
            key=lambda i: i.line,
        )
        new = [
            i for i in issues if " ".join((i.source_line or "").split()) not in present
        ]
        rest = [i for i in issues if i not in new]
        missing = max(0, after - before - len(new))
        named += new + rest[len(rest) - missing :]
    return sorted(named, key=lambda i: i.line)


def _refusal(more: dict, named: list, target: Path) -> str:
    count = sum(after - before for before, after in more.values())
    numbers = ", ".join(f"{rid}: {a} instead of {b}" for rid, (b, a) in more.items())
    lines = [
        f"{RULE_ID}: not written. The change would add {count} "
        f"{'error' if count == 1 else 'errors'} of the SciTeX package rules "
        f"to {target} ({numbers})"
    ]
    for issue in named[:MAX_SHOWN]:
        rule = issue.rule
        lines.append(f"  {rule.id}, line {issue.line}: {_one_line(rule.message)}")
        if rule.suggestion:
            lines.append(f"    Fix: {_one_line(rule.suggestion, MAX_SUGGESTION_CHARS)}")
    if len(named) > MAX_SHOWN:
        lines.append(f"  and {len(named) - MAX_SHOWN} more")
    lines.append("  Errors that the file already has are not refused.")
    lines.extend(_exception_hints(named[:MAX_SHOWN]))
    return "\n".join(lines)


def _exception_hints(issues: list) -> list[str]:
    """How to keep a deliberate exception, for the rules that allow one."""
    from ..linter._exemptions import _NON_EXEMPTABLE_CATEGORIES

    on_line, on_file, never = [], [], []
    for issue in issues:
        rule = issue.rule
        if rule.category in _NON_EXEMPTABLE_CATEGORIES or rule.id == "PS-220":
            group = never
        else:
            # A finding about the whole file has no source line to mark.
            group = on_line if (issue.source_line or "").strip() else on_file
        if rule.id not in group:
            group.append(rule.id)
    hints = []
    if on_line:
        hints.append(
            f"  Deliberate exception: end that line with `# stx-allow: {on_line[0]}`"
            " (the id of its rule)."
        )
    if on_file:
        hints.append(
            "  Deliberate exception for the whole file, in its header: "
            f"`# stx-allow-file: {', '.join(on_file)} (reason: ...)`."
        )
    if never:
        hints.append(f"  No exception is possible for {', '.join(never)}.")
    return hints


# --- helpers ---------------------------------------------------------------------


def _one_line(text, limit: int = 300) -> str:
    line = " ".join(str(text).split())
    return line if len(line) <= limit else line[: limit - 3].rstrip() + "..."


@contextmanager
def _env(name: str, value: str):
    """Set one environment variable for the block.

    The linter's own notices are several long lines; this check says the same
    in one line of its own.
    """
    previous = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if previous is None:
            del os.environ[name]
        else:
            os.environ[name] = previous


@contextmanager
def _time_limit(seconds: float):
    """Raise :class:`_TimeLimitReached` in the block after ``seconds``.

    A signal and not a thread: importing packages in a second thread breaks
    those that set signal handlers. Without SIGALRM (Windows) or outside the
    main thread there is no limit here; the harness has its own (30 s).
    """
    if (
        not hasattr(signal, "setitimer")
        or threading.current_thread() is not threading.main_thread()
    ):
        yield
        return

    def _stop(signum, frame):
        raise _TimeLimitReached

    previous = signal.signal(signal.SIGALRM, _stop)
    # Repeated: a bare `except:` in imported code could swallow the first one.
    outer, _ = signal.setitimer(signal.ITIMER_REAL, seconds, 0.5)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, outer)
        signal.signal(signal.SIGALRM, previous)


__all__ = ["CONFIG_KEY", "RULE_ID", "TIME_LIMIT_S", "check_payload"]

# EOF
