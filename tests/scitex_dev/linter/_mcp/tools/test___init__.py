"""The two skill tools of the linter answer from the installed skill pages.

The installation is a real one in miniature: metadata of an editable install
of this tree, written from its own ``pyproject.toml``. A child Python finds it
first on its path, so the test does not depend on what the environment that
runs it has installed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

tomllib = pytest.importorskip("tomllib")

ROOT = Path(__file__).resolve().parents[5]

_CHILD = """
import json, sys
from scitex_dev.linter._mcp.tools import _register_skills_tools

class Server:
    tools = {}
    def tool(self):
        return lambda fn: self.tools.setdefault(fn.__name__, fn)

server = Server()
_register_skills_tools(server)
name, arguments = json.loads(sys.argv[1])
sys.stdout.write(json.dumps(server.tools[name](**arguments)))
"""


@pytest.fixture
def ask(tmp_path):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    groups = project["project"]["entry-points"]
    lines = ["[scitex_dev.skills]"]
    lines += [f"{k} = {v}" for k, v in groups["scitex_dev.skills"].items()]
    info = tmp_path / "scitex_dev-99.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: scitex-dev\nVersion: 99.0\n"
    )
    (info / "entry_points.txt").write_text("\n".join(lines) + "\n")
    (info / "direct_url.json").write_text(
        json.dumps({"url": ROOT.as_uri(), "dir_info": {"editable": True}})
    )

    def run(tool: str, **arguments):
        path = os.pathsep.join([str(tmp_path), str(ROOT / "src")])
        child = subprocess.run(
            [sys.executable, "-c", _CHILD, json.dumps([tool, arguments])],
            env={**os.environ, "PYTHONPATH": path},
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        return json.loads(child.stdout)

    return run


def test_skills_list_names_the_linter_pages(ask):
    # Arrange
    expected = "07_rule-catalog"
    # Act
    answer = ask("linter_skills_list")
    # Assert
    assert expected in [row["name"] for row in answer.get("skills", [])], answer


def test_skills_get_returns_the_page(ask):
    # Arrange
    page = ROOT / "src/scitex_dev/linter/_skills/scitex-dev-linter/07_rule-catalog.md"
    # Act
    answer = ask("linter_skills_get", name="07_rule-catalog")
    # Assert
    assert answer.get("content") == page.read_text(encoding="utf-8"), answer


# EOF
