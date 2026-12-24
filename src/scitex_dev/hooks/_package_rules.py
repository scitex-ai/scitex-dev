"""Check of the rule ``dev.package-rules-before-write``.

Before a Python file of a research project is written, the installed SciTeX
packages' own lint rules run on the text as it would be AFTER the write. Only
errors that the write ADDS are refused. This module holds no rule itself: the
rules, their severity and their exceptions all come from ``scitex_dev.linter``
and its plugins.

The project switches the rule on in its ``.scitex/dev/config.yaml``::

    project-type: research
    hooks:
      package-rules-before-write: true

FAILURE POLICY. The dispatcher turns an exception into a refusal. Here that
would stop all work in a project because one package is broken, so everything
is caught: the write passes and one line on stderr says that the check did not
run and why. The linter is imported only when the rule is on, because this
check runs before every write in every project.
"""

from __future__ import annotations

import ast
import os
import signal
import threading
import warnings
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import scitex_logging as slogging

RULE_ID = "dev.package-rules-before-write"
CONFIG_KEY = "package-rules-before-write"
TIME_LIMIT_S = 5.0
MAX_SHOWN = 5
MAX_SUGGESTION_CHARS = 200

_CONFIG_REL = Path(".scitex") / "dev" / "config.yaml"
_QUIET_ENV = "SCITEX_DEV_LINTER_QUIET"


class _TimeLimitReached(BaseException):
    """Not an ``Exception``, so that a plugin's own handler does not eat it."""


def check_payload(payload, *, lint=None, time_limit_s=TIME_LIMIT_S, report=None):
    """Return the refusal text (one item) or ``[]``. Never raises.

    ``lint(old, new, path)`` returns ``(old issues, new issues, skipped)`` and
    ``report(line)`` writes one line; both are parameters for the tests.
    """
    report = report or slogging.getLogger(__name__).error
    target = None
    try:
        target = _target_of(payload)
        if target is None or not _is_switched_on(target):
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
    old = target.read_text(encoding="utf-8") if target.is_file() else None
    new = _text_after(payload["tool_name"], payload["tool_input"], old)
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
    added = _added_errors(old_issues, new_issues)
    return [_refusal(added, target)] if added else []


# --- which writes are checked ------------------------------------------------


def _target_of(payload) -> Path | None:
    """The absolute path of the ``.py`` file to be written, else ``None``."""
    tool_input = payload.get("tool_input")
    name = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(name, str) or not name.endswith(".py"):
        return None
    cwd = payload.get("cwd")
    return Path(os.path.abspath(Path(cwd if isinstance(cwd, str) else "") / name))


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


def _added_errors(old_issues, new_issues) -> list:
    """Errors of the new text beyond those of the old one.

    Compared by rule id and source line text, COUNTED: a line that moved is
    not new, a second copy of a bad line is.
    """
    from ..linter._new_only import finding_key

    known = Counter(finding_key(i) for i in old_issues if i.rule.severity == "error")
    added = []
    for issue in new_issues:
        if issue.rule.severity != "error":
            continue
        key = finding_key(issue)
        if known[key]:
            known[key] -= 1
        else:
            added.append(issue)
    return added


def _refusal(added: list, target: Path) -> str:
    noun = "error" if len(added) == 1 else "errors"
    lines = [
        f"{RULE_ID}: not written. The change would add {len(added)} {noun} "
        f"of the SciTeX package rules to {target}"
    ]
    for issue in added[:MAX_SHOWN]:
        rule = issue.rule
        lines.append(f"  {rule.id}, line {issue.line}: {_one_line(rule.message)}")
        if rule.suggestion:
            lines.append(f"    Fix: {_one_line(rule.suggestion, MAX_SUGGESTION_CHARS)}")
    if len(added) > MAX_SHOWN:
        lines.append(f"  and {len(added) - MAX_SHOWN} more")
    lines.append("  Errors that the file already has are not refused.")
    lines.extend(_exception_hints(added[:MAX_SHOWN]))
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
