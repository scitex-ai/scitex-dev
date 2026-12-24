"""The seam "guards", with small real guards in a real settings file."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from scitex_dev._release_tester._guards import check_guards

READ = "import json, sys; command = json.load(sys.stdin)['tool_input']['command']; "
GUARDS = {
    # stops "rm foo.txt", as it should
    "enforce_force_flag.sh": READ + "sys.exit(2 if command == 'rm foo.txt' else 0)",
    # its second file is missing: it lets everything pass
    "deny_heavy_spartan_login.sh": "import sys; sys.exit(0)",
    # stops everything
    "enforce_fd.sh": "import sys; sys.exit(2)",
    # nobody wrote a case for it yet
    "brand_new.sh": "import sys; sys.exit(2)",
}


@pytest.fixture
def result(tmp_path):
    root = tmp_path
    scripts = root / "sent/.claude/hooks/pre-tool-use"
    scripts.mkdir(parents=True)
    hooks = []
    for name, program in GUARDS.items():
        (scripts / name).write_text(f'#!/bin/bash\nexec python3 -c "{program}"\n')
        (scripts / name).chmod(0o755)
        path = f"$HOME/.claude/hooks/pre-tool-use/{name}"
        hooks.append({"type": "command", "command": path})
    settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": hooks}]}}
    (root / "sent/.claude/settings.json").write_text(json.dumps(settings))
    (root / "sent/COMMIT").write_text("abc\n")
    (root / "work").mkdir()
    no_image = SimpleNamespace(file=None)
    return check_guards(root / "sent", no_image, root / "work", root / "log")


def test_guards_that_let_a_bad_call_pass_or_stop_all_calls_fail(result):
    # Arrange
    expected = ["deny_heavy_spartan_login.sh [Bash]", "enforce_fd.sh [Bash]"]
    # Act
    failed = sorted(f["test"] for f in result["failures"])
    # Assert
    assert failed == expected


def test_a_guard_without_a_case_is_not_tested(result):
    # Arrange
    expected = ["brand_new.sh [Bash]"]
    # Act
    untested = [u["test"] for u in result["not_tested"]]
    # Assert
    assert untested == expected


def test_one_failed_guard_fails_the_seam(result):
    # Arrange
    counts = result["counts"]
    # Act
    judged = (result["state"], counts["passed"])
    # Assert
    assert judged == ("failed", 1)


def test_without_the_guards_the_seam_is_not_tested(tmp_path):
    # Arrange
    no_image = SimpleNamespace(file=None)
    # Act
    result = check_guards(tmp_path / "none", no_image, tmp_path, tmp_path / "log")
    # Assert
    assert result["state"] == "not tested"
