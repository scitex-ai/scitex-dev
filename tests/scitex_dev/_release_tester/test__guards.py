"""The seam "guards", with small real guards in a real settings file."""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from scitex_dev._release_tester._guards import check_guards, check_host_guards

READ = "import json, sys; command = json.load(sys.stdin)['tool_input']['command']; "
GUARDS = {
    # stops "rm foo.txt", as it should
    "enforce_force_flag.sh": READ + "sys.exit(2 if command == 'rm foo.txt' else 0)",
    # its second file is missing: it lets everything pass
    "deny_heavy_spartan_login.sh": "import sys; sys.exit(0)",
    # stops everything
    "enforce_fd.sh": "import sys; sys.exit(2)",
    # registered for Bash, but it stops only calls of the tool Task
    "force_background_agents_always.sh": "import sys; sys.exit(2)",
    # it is only there to warn
    "warn_stale_worktree_base.sh": "import sys; sys.exit(0)",
    # nobody wrote a case for it yet
    "brand_new.sh": "import sys; sys.exit(2)",
}


def make_home(home):
    scripts = home / ".claude/hooks/pre-tool-use"
    scripts.mkdir(parents=True)
    hooks = []
    for name, program in GUARDS.items():
        (scripts / name).write_text(f'#!/bin/bash\nexec "{sys.executable}" -c "{program}"\n')
        (scripts / name).chmod(0o755)
        path = f"$HOME/.claude/hooks/pre-tool-use/{name}"
        hooks.append({"type": "command", "command": path})
    settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": hooks}]}}
    (home / ".claude/settings.json").write_text(json.dumps(settings))


@pytest.fixture
def result(tmp_path):
    root = tmp_path
    make_home(root / "sent")
    (root / "sent/COMMIT").write_text("abc\n")
    (root / "work").mkdir()
    no_image = SimpleNamespace(file=None)
    return check_guards(root / "sent", no_image, root / "work", root / "log")


def test_guards_that_never_stop_the_bad_call_or_stop_all_calls_fail(result):
    # Arrange
    expected = [
        "deny_heavy_spartan_login.sh [Bash]",
        "enforce_fd.sh [Bash]",
        "force_background_agents_always.sh [Bash]",
    ]
    # Act
    failed = sorted(f["test"] for f in result["failures"])
    # Assert
    assert failed == expected


def test_a_guard_that_can_never_block_says_what_it_waits_for(result):
    # Arrange
    name = "force_background_agents_always.sh [Bash]"
    # Act
    line = next(f["lines"][0] for f in result["failures"] if f["test"] == name)
    # Assert
    assert line.startswith("can never block") and "waiting for" in line


def test_guards_that_were_not_tested_are_named_with_the_kind(result):
    # Arrange
    expected = [
        ("warn_stale_worktree_base.sh [Bash]", "only warns"),
        ("brand_new.sh [Bash]", "no test case"),
    ]
    # Act
    untested = [(u["test"], u["kind"]) for u in result["not_tested"]]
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


@pytest.fixture
def host_result(tmp_path):
    make_home(tmp_path / "home")
    (tmp_path / "work").mkdir(exist_ok=True)
    return check_host_guards(tmp_path / "home", tmp_path / "work", tmp_path / "log")


def test_the_guards_of_the_host_are_judged_like_those_of_the_agents(
    host_result,
):
    # Arrange
    expected = {"passed": 1, "failed": 3, "not_tested": 2}
    # Act
    counts = {name: host_result["counts"][name] for name in expected}
    # Assert
    assert counts == expected


def test_nothing_is_written_to_the_home_of_the_host(host_result, tmp_path):
    # Arrange
    expected = [".claude"]
    # Act
    found = [path.name for path in (tmp_path / "home").iterdir()]
    # Assert
    assert found == expected


def test_a_host_without_guards_is_not_tested(tmp_path):
    # Arrange
    home = tmp_path / "none"
    # Act
    result = check_host_guards(home, tmp_path, tmp_path / "log")
    # Assert
    assert result["state"] == "not tested"
