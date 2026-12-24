#!/usr/bin/env python3
"""A failing test must not print a secret from the environment.

Each case runs a real pytest in a child process, with a made-up token, and
reads what it printed. ``-vvv`` keeps pytest from shortening the output.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from scitex_dev._core._report_secrets import clean_text, secret_values

FAKE = "made-up-value-0123456789"

SHAPES = {
    "fixture": """
import os, pytest
@pytest.fixture
def env():
    return {"DEMO_TOKEN": os.environ["DEMO_TOKEN"], **os.environ}
def test_it(env):
    assert 1 == 2
""",
    "comparison": """
import os
def test_it():
    assert "NOT_THERE" in dict(os.environ)
""",
    "child_process": """
import os, subprocess, sys
def test_it():
    env = {"DEMO_TOKEN": os.environ["DEMO_TOKEN"], **os.environ}
    subprocess.run([sys.executable, "-c", "raise SystemExit(3)"], env=env, check=True)
""",
    "printed": """
import os
def test_it():
    print(os.environ["DEMO_TOKEN"])
    assert 1 == 2
""",
    "exception": """
import os
def test_it():
    raise RuntimeError("refused: " + os.environ["DEMO_TOKEN"])
""",
    "failed_fixture": """
import os, pytest
@pytest.fixture
def broken():
    raise RuntimeError(os.environ["DEMO_TOKEN"])
def test_it(broken):
    pass
""",
    "removed_by_the_test": """
import os
def test_it():
    raise RuntimeError(os.environ.pop("DEMO_TOKEN"))
""",
    "broken_file": """
import os
raise RuntimeError(os.environ["DEMO_TOKEN"])
""",
}


def _run(folder, source, *options):
    (folder / "test_demo.py").write_text(source)
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(folder),
        "PYTHONPATH": os.pathsep.join(p for p in sys.path if p),
        "DEMO_TOKEN": FAKE,
    }
    argv = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *options]
    run = subprocess.run(
        [*argv, str(folder)], cwd=folder, env=env, capture_output=True, text=True
    )
    return run.stdout + run.stderr


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_failure_names_the_variable_and_not_its_value(tmp_path, shape):
    # Arrange
    source = SHAPES[shape]
    # Act
    printed = _run(tmp_path, source, "-vvv", "--showlocals")
    # Assert
    assert (FAKE in printed, "<value of DEMO_TOKEN>" in printed) == (False, True)


def test_the_result_file_holds_no_secret(tmp_path):
    # Arrange
    result = tmp_path / "result.xml"
    # Act
    _run(tmp_path, SHAPES["printed"], f"--junitxml={result}")
    # Assert
    assert FAKE not in result.read_text()


def test_the_rest_of_the_failure_stays_readable(tmp_path):
    # Arrange
    source = "def test_it():\n    assert 'left' == 'right'\n"
    # Act
    printed = _run(tmp_path, source)
    # Assert
    assert "AssertionError: assert 'left' == 'right'" in printed


@pytest.mark.parametrize(
    "text, cleaned",
    [
        ("{'A': 'made-up-va...'}", "{'A': '<start of A_TOKEN>...'}"),
        ("x...0123456789'}", "x...<end of A_TOKEN>'}"),
        ("nothing to hide...", "nothing to hide..."),
    ],
)
def test_a_shortened_secret_is_removed_too(text, cleaned):
    # Arrange
    secrets = {FAKE: "A_TOKEN"}
    # Act
    result = clean_text(text, secrets)
    # Assert
    assert result == cleaned


@pytest.mark.parametrize(
    "name, value, secret",
    [
        ("GIT_AUTHOR_NAME", "Somebody Else", False),
        ("PAPER_AUTHORS", "Somebody, Another", False),
        ("HTTP_AUTHORIZATION", "not-a-real-one", True),
        ("REGISTRY_AUTH", "not-a-real-one", True),
        ("GH_TOKEN", FAKE, True),
        ("GITHUB_PAT", FAKE, True),
        ("AWS_ACCESS_KEY_ID", FAKE, True),
        ("PATH", FAKE, False),
        ("API_TOKEN_FILE", "/home/somebody/token.txt", False),
        ("USE_TOKEN", "true", False),
    ],
)
def test_which_variables_hold_a_secret(name, value, secret):
    # Arrange
    environ = {name: value}
    # Act
    found = value in secret_values(environ)
    # Assert
    assert found is secret


def test_password_inside_an_address_is_a_secret():
    # Arrange
    environ = {"STORE_DSN": "postgresql://user:not-a-real-one@host/db"}
    # Act
    found = secret_values(environ)
    # Assert
    assert found == {"not-a-real-one": "STORE_DSN"}


def test_each_line_of_a_key_is_a_secret():
    # Arrange
    environ = {"SSH_PRIVATE_KEY": "first-line-of-it\nsecond-line-of-it"}
    # Act
    found = secret_values(environ)
    # Assert
    assert {"first-line-of-it", "second-line-of-it"} <= set(found)


# EOF
