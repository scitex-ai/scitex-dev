#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A commit with more check runs than fit on one page still gets an answer.

``gh api --paginate`` prints one JSON document per page, one after the other;
only ``--slurp`` puts the pages into one list. The ``gh`` used here is a small
executable that answers in exactly these two shapes. The code under test runs
in a child Python that finds this executable first on its PATH.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys

HEAD = "fdce9aae19bc44be244e7d85ca432c343149e698"

_GH = """#!{python} -IS
import json, sys

HEAD = {head!r}
args = sys.argv[1:]


def run(number, conclusion):
    return {{
        "id": number, "name": f"check-{{number}}", "status": "completed",
        "conclusion": conclusion, "head_sha": HEAD,
    }}


if args[:2] == ["pr", "view"]:
    print(json.dumps({{
        "headRefOid": HEAD, "state": "OPEN",
        "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
    }}))
    raise SystemExit
if "/check-runs" in args[1]:
    pages = [
        {{"total_count": 2, "check_runs": [run(1, "success")]}},
        {{"total_count": 2, "check_runs": [run(2, {second!r})]}},
    ]
else:
    pages = [{{"total_count": 0, "workflow_runs": []}}]
if "--slurp" in args:
    print(json.dumps(pages))
else:
    print("".join(json.dumps(page) for page in pages))
"""

_CHILD = (
    "from scitex_dev.ci._mergeable import readiness\n"
    "print(readiness('1', 'o/r').readiness.name)\n"
)


def _ask(tmp_path, second: str) -> str:
    """The verdict for two pages of one check each; ``second`` is on page two."""
    gh = tmp_path / "gh"
    gh.write_text(_GH.format(python=sys.executable, head=HEAD, second=second))
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    environment = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    child = subprocess.run(
        [sys.executable, "-c", _CHILD],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return child.stdout.strip().splitlines()[-1]


def test_two_pages_of_passed_checks_are_ready(tmp_path):
    # Arrange
    second = "success"
    # Act
    verdict = _ask(tmp_path, second)
    # Assert
    assert verdict == "READY"


def test_a_failed_check_on_the_second_page_blocks(tmp_path):
    # Arrange
    second = "failure"
    # Act
    verdict = _ask(tmp_path, second)
    # Assert
    assert verdict == "NOT_READY"


# EOF
