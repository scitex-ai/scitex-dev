"""The rule ``dev.package-rules-before-write``: real files, real linter."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scitex_dev._hook_rules import provide
from scitex_dev.hooks._dispatch import dispatch
from scitex_dev.hooks._package_rules import RULE_ID, check_payload

SOURCE = Path(__file__).resolve().parents[3] / "src"
ON = "project-type: research\nhooks:\n  package-rules-before-write: true\n"
# STX-I008 needs no other package, so it runs in every test environment. The
# project makes it an error. STX-PA002 comes from scitex-io.
PIN = '[tool.scitex-dev.linter.per-rule-severity]\n"STX-I008" = "error"\n'
BAD = "from scitex_io._save import save"
BAD_OPEN = 'HANDLE = open("notes.txt")'


@pytest.fixture
def project(tmp_path):
    """A research project that switched the rule on."""
    _configure(tmp_path, ON)
    (tmp_path / "pyproject.toml").write_text(PIN)
    (tmp_path / "scripts" / "demo").mkdir(parents=True)
    return tmp_path


def _configure(root, text):
    folder = root / ".scitex" / "dev"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.yaml").write_text(text)


def _script(root, text=None, name="plot_demo.py"):
    path = root / "scripts" / "demo" / name
    if text is not None:
        path.write_text(text)
    return path


def _payload(tool, path, event="PreToolUse", **tool_input):
    return {
        "hook_event_name": event,
        "tool_name": tool,
        "tool_input": {"file_path": str(path), **tool_input},
    }


def _write(path, content):
    return _payload("Write", path, content=content)


def _edit(path, old, new, **extra):
    return _payload("Edit", path, old_string=old, new_string=new, **extra)


def _run(payload, **parameters):
    """(findings, reported lines) of one call."""
    lines = []
    # A busy test host may need longer than the limit of the real hook.
    parameters.setdefault("time_limit_s", 60)
    return check_payload(payload, report=lines.append, **parameters), lines


# --- the declaration -------------------------------------------------------------


def test_rule_is_declared_as_a_refusal_before_file_writes():
    # Arrange
    rules = {rule.id: rule for rule in provide()}
    # Act
    rule = rules[RULE_ID]
    # Assert
    assert (rule.event, rule.severity, rule.matches) == (
        "pre-tool-use",
        "deny",
        ("Write", "Edit", "MultiEdit", "write_file", "patch"),
    )


# --- when it acts -----------------------------------------------------------------


def test_new_script_with_an_error_is_refused(project):
    # Arrange
    payload = _write(_script(project), BAD + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert len(findings) == 1 and "STX-I008, line 1:" in findings[0]


def test_rule_of_an_installed_package_is_applied_too(project):
    # Arrange
    pytest.importorskip("scitex_io")
    payload = _write(_script(project), BAD_OPEN + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert "STX-PA002, line 1:" in "".join(findings)


@pytest.mark.parametrize(
    "config",
    [
        "project-type: research\n",
        "project-type: research\nhooks:\n  package-rules-before-write: false\n",
        "project-type: research\npackage-rules-before-write: true\n",
        "project-type: pip\nhooks:\n  package-rules-before-write: true\n",
        "hooks:\n  package-rules-before-write: true\n",
    ],
    ids=["no-key", "false", "wrong-place", "not-research", "no-type"],
)
def test_project_that_did_not_switch_it_on_gets_no_finding(project, config):
    # Arrange
    _configure(project, config)
    # Act
    result = _run(_write(_script(project), BAD + "\n"))
    # Assert
    assert result == ([], [])


def test_research_in_a_list_of_types_counts(project):
    # Arrange
    _configure(project, ON.replace("research", "[pip, research]"))
    # Act
    findings, _ = _run(_write(_script(project), BAD + "\n"))
    # Assert
    assert len(findings) == 1


def test_nearest_project_config_decides(project):
    # Arrange
    inner = project / "scripts" / "demo"
    _configure(inner, "project-type: research\n")
    # Act
    result = _run(_write(_script(project), BAD + "\n"))
    # Assert
    assert result == ([], [])


def test_file_outside_any_project_gets_no_finding(tmp_path):
    # Arrange
    payload = _write(tmp_path / "plot_demo.py", BAD + "\n")
    # Act
    result = _run(payload)
    # Assert
    assert result == ([], [])


def test_other_file_types_get_no_finding(project):
    # Arrange
    payload = _write(project / "scripts" / "notes.md", BAD + "\n")
    # Act
    result = _run(payload)
    # Assert
    assert result == ([], [])


def test_relative_path_is_taken_from_the_folder_of_the_call(project):
    # Arrange
    payload = _write("scripts/demo/plot_demo.py", BAD + "\n")
    payload["cwd"] = str(project)
    # Act
    findings, _ = _run(payload)
    # Assert
    assert len(findings) == 1


def test_linter_is_not_imported_where_the_rule_is_off(project):
    # Arrange
    _configure(project, "project-type: research\n")
    code = (
        "import json, sys\n"
        "from scitex_dev.hooks._package_rules import check_payload\n"
        "check_payload(json.load(sys.stdin))\n"
        'sys.exit(any(m.startswith("scitex_dev.linter") for m in sys.modules))\n'
    )
    # Act
    result = _python(["-c", code], _write(_script(project), BAD + "\n"))
    # Assert
    assert result.returncode == 0, result.stderr


# --- the text after the change ------------------------------------------------------


def test_edit_that_adds_an_error_is_refused_with_its_line(project):
    # Arrange
    path = _script(project, "A = 1\nB = 2\n")
    # Act
    findings, _ = _run(_edit(path, "B = 2", f"B = 2\n{BAD}"))
    # Assert
    assert "STX-I008, line 3:" in "".join(findings)


def test_edit_leaves_the_file_on_disk_alone(project):
    # Arrange
    path = _script(project, "A = 1\n")
    # Act
    _run(_edit(path, "A = 1", BAD))
    # Assert
    assert path.read_text() == "A = 1\n"


def test_multiedit_applies_its_edits_one_after_the_other(project):
    # Arrange
    path = _script(project, "A = 1\n")
    edits = [
        {"old_string": "A = 1", "new_string": "HERE"},
        {"old_string": "HERE", "new_string": BAD},
    ]
    # Act
    findings, _ = _run(_payload("MultiEdit", path, edits=edits))
    # Assert
    assert len(findings) == 1


def test_replace_all_changes_every_place(project):
    # Arrange
    path = _script(project, "HERE\nA = 1\nHERE\n")
    # Act
    findings, _ = _run(_edit(path, "HERE", BAD, replace_all=True))
    # Assert
    assert "would add 2 errors" in "".join(findings)


@pytest.mark.parametrize(
    "old_string", ["ABSENT", "HERE"], ids=["missing", "not-unique"]
)
def test_edit_that_does_not_apply_is_left_to_the_tool(project, old_string):
    # Arrange
    path = _script(project, "HERE\nHERE\n")
    # Act
    result = _run(_edit(path, old_string, BAD))
    # Assert
    assert result == ([], [])


def test_multiedit_with_one_edit_that_does_not_apply_is_left_to_the_tool(project):
    # Arrange
    path = _script(project, "A = 1\n")
    edits = [
        {"old_string": "A = 1", "new_string": BAD},
        {"old_string": "ABSENT", "new_string": "B = 2"},
    ]
    # Act
    result = _run(_payload("MultiEdit", path, edits=edits))
    # Assert
    assert result == ([], [])


def test_edit_with_empty_old_text_creates_the_file(project):
    # Arrange
    path = _script(project)
    # Act
    findings, _ = _run(_edit(path, "", BAD + "\n"))
    # Assert
    assert len(findings) == 1


# --- only what is added -------------------------------------------------------------


def test_edit_elsewhere_in_a_file_with_errors_passes(project):
    # Arrange
    path = _script(project, f"A = 1\n{BAD}\n")
    # Act
    findings, _ = _run(_edit(path, "A = 1", "A = 1\nB = 2\nC = 3"))
    # Assert
    assert findings == []


def test_file_with_errors_can_be_repaired_step_by_step(project):
    # Arrange
    path = _script(project, f"{BAD}\n{BAD_OPEN}\n")
    # Act
    findings, _ = _run(_write(path, f"{BAD}\n"))
    # Assert
    assert findings == []


def test_second_copy_of_a_line_with_an_error_is_refused(project):
    # Arrange
    path = _script(project, f"{BAD}\n")
    # Act
    findings, _ = _run(_write(path, f"{BAD}\nA = 1\n{BAD}\n"))
    # Assert
    assert (
        "would add 1 error " in findings[0],
        "STX-I008, line 3:" in findings[0],
    ) == (True, True)


def test_edit_of_a_line_that_already_has_the_error_passes(project):
    # Arrange
    path = _script(project, f"A = 1\n{BAD}\n")
    # Act
    findings, _ = _run(_edit(path, BAD, BAD + ", load"))
    # Assert
    assert findings == []


def test_net_increase_names_only_the_line_that_is_new(project):
    # Arrange
    path = _script(project, f"{BAD}\nA = 1\n")
    # Act
    findings, _ = _run(_edit(path, "A = 1", BAD + ", load"))
    # Assert
    assert (
        "(STX-I008: 2 instead of 1)" in findings[0],
        findings[0].count("STX-I008, line 2:"),
        findings[0].count(", line "),
    ) == (True, 1, 1)


def test_repair_of_one_rule_does_not_pay_for_an_error_of_another(project):
    # Arrange
    outside = project / "analysis.py"
    outside.write_text(f'{BAD}\nif __name__ == "__main__":\n    pass\n')
    # Act: the import error goes, the missing main guard (STX-S002) comes.
    findings, _ = _run(_write(outside, "A = 1\n"))
    # Assert
    assert "(STX-S002: 1 instead of 0)" in "".join(findings)


def test_warning_alone_is_not_refused(project):
    # Arrange: STX-I008 is a warning unless the project says otherwise.
    (project / "pyproject.toml").unlink()
    payload = _write(_script(project), BAD + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert findings == []


# --- the refusal ----------------------------------------------------------------------


def test_refusal_gives_a_suggestion(project):
    # Arrange
    payload = _write(_script(project), BAD + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert "\n    Fix: " in "".join(findings)


def test_refusal_says_how_to_keep_an_exception(project):
    # Arrange
    payload = _write(_script(project), BAD + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert "# stx-allow: STX-I008" in "".join(findings)


def test_exception_named_in_the_refusal_is_accepted(project):
    # Arrange
    payload = _write(_script(project), f"{BAD}  # stx-allow: STX-I008\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert findings == []


def test_finding_about_the_whole_file_names_the_file_exception(project):
    # Arrange: a script outside scripts/ without a main guard is STX-S002.
    payload = _write(project / "analysis.py", "A = 1\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert "# stx-allow-file: STX-S002 (reason: ...)" in "".join(findings)


def test_rule_without_exceptions_is_not_given_one(project):
    # Arrange
    folder = project / "tests"
    folder.mkdir()
    text = "def test_nothing_is_checked_here():\n    value = 1\n"
    # Act
    findings, _ = _run(_write(folder / "test_demo.py", text))
    # Assert
    assert "No exception is possible for STX-TQ001" in "".join(findings)


def test_more_than_five_findings_are_counted(project):
    # Arrange
    payload = _write(_script(project), f"{BAD}\n" * 7)
    # Act
    findings, _ = _run(payload)
    # Assert
    assert (findings[0].count("STX-I008, line"), "and 2 more" in findings[0]) == (
        5,
        True,
    )


# --- when the linter cannot run ---------------------------------------------------------


def _broken_plugin(old, new, target):
    raise ImportError("the plugin of package x is broken")


def _exiting_plugin(old, new, target):
    raise SystemExit(2)


def _slow_plugin(old, new, target):
    try:
        time.sleep(30)
    except Exception:
        pass
    return [], [], []


@pytest.mark.parametrize(
    "lint, why",
    [
        (_broken_plugin, "the plugin of package x is broken"),
        (_exiting_plugin, "SystemExit"),
        (_slow_plugin, "longer than 0.2 s"),
    ],
)
def test_linter_that_cannot_run_lets_the_write_pass_with_one_line(project, lint, why):
    # Arrange
    payload = _write(_script(project), BAD + "\n")
    # Act
    findings, lines = _run(payload, lint=lint, time_limit_s=0.2)
    # Assert
    assert (findings, len(lines), "DID NOT RUN" in lines[0], why in lines[0]) == (
        [],
        1,
        True,
        True,
    )


def test_time_limit_is_removed_after_the_check(project):
    # Arrange
    import signal

    def state():
        # Not the remaining seconds: the timer of pytest-timeout runs on.
        running = signal.getitimer(signal.ITIMER_REAL)[0] > 0
        return signal.getsignal(signal.SIGALRM), running

    before = state()
    # Act
    _run(_write(_script(project), "A = 1\n"))
    # Assert
    assert state() == before


@pytest.mark.parametrize(
    "present, new",
    [("A = 1\n", "def broken(:\n"), ("def broken(:\n", BAD + "\n")],
    ids=["new-text", "present-text"],
)
def test_text_that_is_not_python_passes_with_one_line(project, present, new):
    # Arrange
    path = _script(project, present)
    # Act
    findings, lines = _run(_write(path, new))
    # Assert
    assert (findings, len(lines), "not valid Python" in lines[0]) == ([], 1, True)


@pytest.mark.parametrize(
    "config",
    [
        ON + "broken: [\n",
        ON.replace("true", "sometimes"),
    ],
    ids=["not-yaml", "not-a-boolean"],
)
def test_config_that_cannot_be_read_is_reported(project, config):
    # Arrange
    _configure(project, config)
    # Act
    findings, lines = _run(_write(_script(project), BAD + "\n"))
    # Assert
    assert (findings, len(lines), "DID NOT RUN" in lines[0]) == ([], 1, True)


def test_skipped_rules_are_reported_in_one_line(project):
    # Arrange
    def lint(old, new, target):
        return [], [], ["`scitex` cannot be imported", "no IO rules"]

    # Act
    _, lines = _run(_write(_script(project), BAD + "\n"), lint=lint)
    # Assert
    assert len(lines) == 1 and "did not run" in lines[0] and "`scitex`" in lines[0]


# --- the file tools of Hermes ------------------------------------------------------------


def _hermes(tool, **tool_input):
    return {
        "hook_event_name": "pre_tool_call",
        "tool_name": tool,
        "tool_input": tool_input,
    }


def test_hermes_write_file_with_an_error_is_refused(project):
    # Arrange
    payload = _hermes("write_file", path=str(_script(project)), content=BAD + "\n")
    # Act
    findings, _ = _run(payload)
    # Assert
    assert len(findings) == 1


@pytest.mark.parametrize("extra", [{}, {"mode": "replace"}], ids=["default", "replace"])
def test_hermes_patch_that_adds_an_error_is_refused(project, extra):
    # Arrange
    path = _script(project, "A = 1\n")
    payload = _hermes(
        "patch", path=str(path), old_string="A = 1", new_string=BAD, **extra
    )
    # Act
    findings, _ = _run(payload)
    # Assert
    assert len(findings) == 1


def test_hermes_patch_on_a_text_found_twice_is_left_to_the_tool(project):
    # Arrange
    path = _script(project, "HERE\nHERE\n")
    payload = _hermes("patch", path=str(path), old_string="HERE", new_string=BAD)
    # Act
    result = _run(payload)
    # Assert
    assert result == ([], [])


@pytest.mark.parametrize(
    "tool_input, why",
    [
        ({"path": "{path}", "old_string": "A  = 1", "new_string": BAD}, "similar text"),
        (
            {"path": "scripts/demo/plot_demo.py", "old_string": "A", "new_string": BAD},
            "relative path",
        ),
        (
            {"mode": "patch", "patch": "*** Update File: {path}\n-A = 1\n+B = 1\n"},
            "mode='patch'",
        ),
        (
            {"mode": "patch", "patch": "*** Move File: /x/a.txt -> {path}\n"},
            "mode='patch'",
        ),
    ],
    ids=["similar-text", "relative-path", "patch-format", "patch-move"],
)
def test_hermes_call_with_unknown_result_passes_with_one_line(project, tool_input, why):
    # Arrange
    path = str(_script(project, "A = 1\n"))
    filled = {key: value.replace("{path}", path) for key, value in tool_input.items()}
    payload = dict(_hermes("patch", **filled), cwd=str(project))
    # Act
    findings, lines = _run(payload)
    # Assert
    assert (findings, len(lines), "DID NOT RUN" in lines[0], why in lines[0]) == (
        [],
        1,
        True,
        True,
    )


def test_hermes_patch_format_where_the_rule_is_off_says_nothing(project):
    # Arrange
    _configure(project, "project-type: research\n")
    patch = f"*** Update File: {_script(project)}\n-A = 1\n+B = 1\n"
    # Act
    result = _run(_hermes("patch", mode="patch", patch=patch))
    # Assert
    assert result == ([], [])


# --- the whole way: dispatcher and hook command -------------------------------------------


@pytest.mark.parametrize("event", ["PreToolUse", "pre_tool_call"])
def test_dispatcher_refuses_an_added_error(project, event):
    # Arrange
    payload = _payload("Write", _script(project), event, content=BAD + "\n")
    # Act
    findings = dispatch(payload, provider="scitex-dev")
    # Assert
    assert len(findings) == 1 and findings[0].startswith(RULE_ID)


@pytest.mark.parametrize("event", ["PreToolUse", "pre_tool_call"])
def test_dispatcher_lets_a_clean_edit_pass(project, event):
    # Arrange
    path = _script(project, "A = 1\n")
    payload = _payload("Edit", path, event, old_string="A = 1", new_string="A = 2")
    # Act
    findings = dispatch(payload, provider="scitex-dev")
    # Assert
    assert findings == []


def _python(arguments, payload, extra_path=()):
    env = dict(
        os.environ,
        # Keep what is there: CI gives the newest packages through PYTHONPATH.
        PYTHONPATH=os.pathsep.join(
            [*map(str, extra_path), str(SOURCE)]
            + [part for part in [os.environ.get("PYTHONPATH")] if part]
        ),
        SCITEX_DEV_NO_DRIFT_WARN="1",
        SCITEX_LOGGING_FORCE_COLOR="0",
    )
    return subprocess.run(
        [sys.executable, *arguments],
        input=json.dumps(payload),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _hook_command(payload, **kwargs):
    arguments = ["-m", "scitex_dev.hooks.dispatch", "--provider", "scitex-dev"]
    # The command has the real time limit, which a busy test host can exceed.
    for _ in range(5):
        result = _python(arguments, payload, **kwargs)
        if "it took longer than" not in result.stderr:
            break
    return result


def test_hook_command_refuses_with_exit_status_two(project):
    # Arrange
    payload = _write(_script(project), BAD + "\n")
    # Act
    result = _hook_command(payload)
    # Assert
    assert (result.returncode, "STX-I008, line 1:" in result.stderr) == (2, True)


def test_hook_command_tells_claude_that_the_check_did_not_run(project):
    # Arrange
    payload = _write(_script(project), "def broken(:\n")
    # Act
    answer = json.loads(_hook_command(payload).stdout)
    # Assert
    assert (
        "DID NOT RUN" in answer["systemMessage"],
        answer["hookSpecificOutput"],
    ) == (
        True,
        {
            "hookEventName": "PreToolUse",
            "additionalContext": answer["systemMessage"],
        },
    )


@pytest.mark.parametrize(
    "event, content",
    [
        ("pre_tool_call", "def broken(:\n"),
        ("PreToolUse", BAD + "\n"),
        ("pre_tool_call", BAD + "\n"),
    ],
    ids=["hermes-not-run", "claude-refused", "hermes-refused"],
)
def test_hook_command_keeps_stdout_empty_otherwise(project, event, content):
    # Arrange
    payload = _payload("Write", _script(project), event, content=content)
    # Act
    result = _hook_command(payload)
    # Assert
    assert (result.stdout, result.stderr != "") == ("", True)


def test_hook_command_says_nothing_where_the_rule_is_off(project):
    # Arrange
    _configure(project, "project-type: research\n")
    # Act
    result = _hook_command(_write(_script(project), BAD + "\n"))
    # Assert
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_hook_command_passes_when_an_installed_plugin_is_broken(project, tmp_path):
    # Arrange: a real distribution whose plugin module does not exist.
    installed = tmp_path / "installed"
    info = installed / "broken_rules-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: broken-rules\nVersion: 1.0\n"
    )
    (info / "entry_points.txt").write_text(
        "[scitex_dev.linter.plugins]\nbroken = broken_rules_absent:get_plugin\n"
    )
    payload = _write(_script(project), BAD + "\n")
    # Act
    result = _hook_command(payload, extra_path=[installed])
    # Assert
    assert (
        result.returncode,
        result.stderr.count("DID NOT RUN"),
        "broken_rules_absent" in result.stderr,
    ) == (0, 1, True)
