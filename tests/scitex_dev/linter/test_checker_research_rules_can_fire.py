"""Every rule meant for research projects can fire where research code lives.

A rule that can never fire reads like a clean result. STX-S001 was one: a
research project keeps its analysis under ``scripts/``, and ``is_script()``
said "utility script called by shell" for every file there (#1215). STX-S002,
S003, S005 and P010 were silent for the same reason.

So each active rule has an example here that breaks it, at a place inside a
real research project on disk, and the test asks for the finding. A new engine
rule without an example fails; a new rule of an installed plugin is shown as
skipped, because a release of another package must not turn this suite red.
"""

from __future__ import annotations

import sys

import pytest
from scitex_dev.linter import _emit
from scitex_dev.linter._dispatch import lint_file
from scitex_dev.linter._packages import detect
from scitex_dev.linter._plugin_loader import load_plugins
from scitex_dev.linter.rules import ALL_RULES

_ANALYSIS = "scripts/analysis/compute_power.py"
_TEST = "tests/scripts/test_power.py"
_GUARD = "\nif __name__ == '__main__':\n    main()\n"
_PLAIN = "def main():\n    return 0\n" + _GUARD
_SESSION = (
    "import scitex_session as stx\n{imports}\n"
    "@stx.session\ndef main():\n    {body}\n" + _GUARD
)
_PLT = "import matplotlib.pyplot as plt\n"
_AX = "fig, ax = plt.subplots()\n"
_NP = "import numpy as np\n"
_IO = "import scitex_io\n"

# rule id -> (place in the project, source that breaks the rule)
_EXAMPLES = {
    "STX-S001": (_ANALYSIS, _PLAIN),
    "STX-S002": (_ANALYSIS, "def main():\n    return 0\n"),
    "STX-S003": (_ANALYSIS, "import argparse\n" + _PLAIN),
    "STX-S004": (_ANALYSIS, _SESSION.format(imports="", body="pass")),
    "STX-S005": (_ANALYSIS, _PLAIN),
    "STX-S006": (_ANALYSIS, _SESSION.format(imports="", body="return 0")),
    "STX-S007": (_ANALYSIS, "from scitex_io import load_configs\nc = load_configs()\n"),
    "STX-S008": (_ANALYSIS, "window = 256\n"),
    "STX-S009": ("scripts/compute_power.py", _PLAIN),
    "STX-S010": ("scripts/analysis/01_spectrum.py", _PLAIN),
    "STX-S011": (
        _ANALYSIS,
        _SESSION.format(imports="", body="return 0").replace("    main()", "    pass"),
    ),
    "STX-P010": (
        _ANALYSIS,
        _SESSION.format(imports="import figrecipe as fr\n", body="return 0"),
    ),
    "STX-P005": (_ANALYSIS, _SESSION.format(imports="", body="print(1)")),
    "STX-P001": (_ANALYSIS, "ax.plot(x)\n"),
    "STX-P002": (_ANALYSIS, "ax.scatter(x, y)\n"),
    "STX-P003": (_ANALYSIS, "ax.bar(x, y)\n"),
    "STX-P004": (_ANALYSIS, _PLT + "plt.show()\n"),
    "STX-P006": (_ANALYSIS, "ax.scatter(x, y, s=3)\n"),
    "STX-P007": (_ANALYSIS, "ax.set_title('t', fontsize=8)\n"),
    "STX-P008": (_ANALYSIS, _PLT + "plt.subplots(figsize=(4, 3))\n"),
    "STX-P009": (_ANALYSIS, "ax.plot(x, linewidth=2)\n"),
    "STX-EH001": (_ANALYSIS, "try:\n    import torch\nexcept ImportError:\n    pass\n"),
    "STX-EX001": (_ANALYSIS, "# stx-allow-file: STX-S001\n" + _PLAIN),
    "STX-HPC001": (_ANALYSIS, "OPTION = 'ControlMaster" + "=no'\n"),
    "STX-NET001": (_ANALYSIS, "import requests\nrequests.get('http://x')\n"),
    "STX-NL001": (_ANALYSIS, "N = 10000\n"),
    "STX-I001": (_ANALYSIS, _PLT),
    "STX-I002": (_ANALYSIS, "from scipy import stats\n"),
    "STX-I003": (_ANALYSIS, "import pickle\n"),
    "STX-I006": (_ANALYSIS, "import random\n"),
    "STX-I007": (_ANALYSIS, "import logging\n"),
    "STX-I008": (_ANALYSIS, "from scitex_io._save import save\n"),
    "STX-I009": (_ANALYSIS, "import seaborn as sns\n"),
    "STX-IO001": (_ANALYSIS, _NP + "np.save('a.npy', x)\n"),
    "STX-IO002": (_ANALYSIS, _NP + "np.load('a.npy')\n"),
    "STX-IO003": (_ANALYSIS, "import pandas as pd\npd.read_csv('a.csv')\n"),
    "STX-IO004": (_ANALYSIS, "df.to_csv('a.csv')\n"),
    "STX-IO005": (_ANALYSIS, "import pickle\npickle.load(f)\n"),
    "STX-IO006": (_ANALYSIS, "import json\njson.load(f)\n"),
    "STX-IO007": (_ANALYSIS, "fig.savefig('a.png')\n"),
    "STX-IO008": (_ANALYSIS, "import torch\ntorch.load('a.pt')\n"),
    "STX-IO009": (_ANALYSIS, "import joblib\njoblib.load('a.pkl')\n"),
    "STX-IO010": (_ANALYSIS, "import yaml\nyaml.safe_load(f)\n"),
    "STX-IO011": (_ANALYSIS, "import scipy.io as sio\nsio.loadmat('a.mat')\n"),
    "STX-IO012": (_ANALYSIS, "import cv2\ncv2.imread('a.png')\n"),
    "STX-IO013": (_ANALYSIS, "import h5py\nh5py.File('a.h5')\n"),
    "STX-IO014": (_ANALYSIS, _IO + "scitex_io.save(x, './a.nosuchext')\n"),
    "STX-IO015": (_ANALYSIS, "import sqlite3\nsqlite3.connect('a.db')\n"),
    "STX-IO016": (_ANALYSIS, "from pathlib import Path\nPath('a').write_text('x')\n"),
    "STX-IO017": (_ANALYSIS, "from pathlib import Path\nPath('a').read_text()\n"),
    "STX-IO018": (_ANALYSIS, "import shutil\nshutil.copy('a.csv', 'b.csv')\n"),
    "STX-IO019": (_ANALYSIS, "import os\nos.remove('a.csv')\n"),
    "STX-PA001": (_ANALYSIS, _IO + "scitex_io.load('/data/a.csv')\n"),
    "STX-PA002": (_ANALYSIS, "open('a.csv')\n"),
    "STX-PA003": (_ANALYSIS, "import os\nos.makedirs('a')\n"),
    "STX-PA004": (_ANALYSIS, "import os\nos.chdir('a')\n"),
    "STX-PA005": (_ANALYSIS, _IO + "scitex_io.load('a.csv')\n"),
    "STX-FM001": (_ANALYSIS, _PLT + "plt.figure(figsize=(4, 3))\n"),
    "STX-FM002": (_ANALYSIS, _PLT + "plt.tight_layout()\n"),
    "STX-FM003": (_ANALYSIS, "fig.savefig('a.png', bbox_inches='tight')\n"),
    "STX-FM004": (_ANALYSIS, _PLT + "plt.subplots(constrained_layout=True)\n"),
    "STX-FM005": (_ANALYSIS, "fig.subplots_adjust(left=0.1)\n"),
    "STX-FM006": (_ANALYSIS, _PLT + "plt.savefig('a.png')\n"),
    "STX-FM007": (_ANALYSIS, _PLT + "plt.rcParams['font.size'] = 8\n"),
    "STX-FM008": (_ANALYSIS, "fig.set_size_inches(4, 3)\n"),
    "STX-FM009": (_ANALYSIS, "ax.set_position([0, 0, 1, 1])\n"),
    "STX-FM010": (_ANALYSIS, "ax.set_xlabel('x')\n"),
    "STX-FM011": (_ANALYSIS, "ax.spines['top'].set_visible(False)\n"),
    "STX-FM012": (_ANALYSIS, "import cv2\ncv2.hconcat([a, b])\n"),
    "STX-FM013": (
        _ANALYSIS,
        "import cv2\nsmall = cv2.resize(a, (3, 3))\ncv2.hconcat([small, b])\n",
    ),
    "STX-FM016": (_ANALYSIS, _PLT + _AX),
    "STX-FM017": (_ANALYSIS, "ax.text(0, 0, 'p = 0.03, n = 12')\n"),
    "STX-FM018": (_ANALYSIS, "ax.imshow(image)\n"),
    "STX-FM019": (_ANALYSIS, _PLT + _AX + "fig.savefig('a.png')\n"),
    "STX-FIG001": (
        _ANALYSIS,
        _PLT
        + "fig, (left, right) = plt.subplots(1, 2)\n"
        + "left.set_xlim(0, 1)\nright.set_xlim(0, 5)\n",
    ),
    "STX-NM001": (_TEST, "from unittest import mock\n"),
    "STX-NM002": (_TEST, "def test_a_b_c(monkeypatch):\n    assert True\n"),
    "STX-NM003": (_TEST, "from unittest.mock import patch\n"),
    "STX-TQ001": (_TEST, "def test_a_b_c():\n    pass\n"),
    "STX-TQ002": (_TEST, "def test_a_b_c():\n    assert True\n"),
    "STX-TQ003": (_TEST, "def test_a():\n    assert True\n"),
    "STX-TQ004": (
        _TEST,
        "import pytest\n\n@pytest.fixture(scope='session')\n"
        "def store():\n    d = {}\n    d['a'] = 1\n    d.update(b=2)\n    return d\n",
    ),
    "STX-TQ005": (
        _TEST,
        "import pytest\n\n@pytest.fixture\ndef f():\n    h = open('a')\n    return h\n",
    ),
    "STX-TQ006": (
        _TEST,
        "import pytest\n\n@pytest.mark.parametrize('x', [1, 2])\n"
        "def test_a_b_c(x):\n    if x:\n        assert x\n    else:\n        assert x\n",
    ),
    "STX-TQ007": (_TEST, "def test_a_b_c():\n    assert 1\n    assert 2\n"),
}

# Not for the Python code of a research project.
_ELSEWHERE = {
    "PS-220": "only below src/, the source of a package",
}
_ELSEWHERE_CATEGORIES = {"ui": "HTML, CSS and JSON of web apps"}

_RULES = {**load_plugins()["rules"], **ALL_RULES}
_MEANT_FOR_RESEARCH = sorted(
    rule_id
    for rule_id, rule in _RULES.items()
    if rule_id not in _ELSEWHERE and rule.category not in _ELSEWHERE_CATEGORIES
)


def _project(root, project_type):
    marker = root / ".scitex" / "dev" / "config.yaml"
    marker.parent.mkdir(parents=True)
    marker.write_text(f"project-type: {project_type}\n")
    return root


def _example_or_skip(rule_id):
    if rule_id not in _EXAMPLES:
        pytest.skip(f"no example for {rule_id}, a new rule of a plugin")
    return _EXAMPLES[rule_id]


def _fired(root, place, source):
    """Rule ids reported for *source* at *place* in the project *root*.

    A rule whose ``requires`` package is not installed here is counted when
    the engine asked to report it; an installed package must give the finding.
    """
    file = root / place
    file.parent.mkdir(parents=True)
    file.write_text(source)
    waiting = set()
    previous = sys.getprofile()

    def record(frame, event, arg):
        if event == "call" and frame.f_code is _emit.add_issue.__code__:
            rule = frame.f_locals["rule"]
            if rule is not None and not detect().get(rule.requires, True):
                waiting.add(rule.id)

    sys.setprofile(record)
    try:
        issues = lint_file(str(file))
    finally:
        sys.setprofile(previous)
    return waiting | {issue.rule.id for issue in issues}


@pytest.mark.parametrize("rule_id", sorted(ALL_RULES))
def test_every_engine_rule_has_an_example_here(rule_id):
    # Arrange
    known = _EXAMPLES.keys() | _ELSEWHERE.keys()
    # Act
    has_example = rule_id in known
    # Assert
    assert has_example, f"add an example that breaks {rule_id}"


@pytest.mark.parametrize("rule_id", _MEANT_FOR_RESEARCH)
def test_rule_can_fire_in_a_research_project(tmp_path, rule_id):
    # Arrange
    place, source = _example_or_skip(rule_id)
    root = _project(tmp_path, "research")
    # Act
    fired = _fired(root, place, source)
    # Assert
    assert rule_id in fired


@pytest.mark.parametrize("rule_id", ["STX-S001", "STX-S002", "STX-S003"])
def test_script_structure_rule_is_an_error_in_a_research_project(tmp_path, rule_id):
    # Arrange
    place, source = _EXAMPLES[rule_id]
    file = _project(tmp_path, "research") / place
    file.parent.mkdir(parents=True)
    file.write_text(source)
    # Act
    severities = {i.rule.severity for i in lint_file(str(file)) if i.rule.id == rule_id}
    # Assert
    assert severities == {"error"}


@pytest.mark.parametrize("rule_id", ["STX-S001", "STX-S002", "STX-S003"])
def test_project_lowers_a_script_structure_rule_by_its_own_setting(tmp_path, rule_id):
    # Arrange
    place, source = _EXAMPLES[rule_id]
    root = _project(tmp_path, "research")
    (root / "pyproject.toml").write_text(
        f'[tool.scitex-dev.linter.per-rule-severity]\n"{rule_id}" = "warning"\n'
    )
    file = root / place
    file.parent.mkdir(parents=True)
    file.write_text(source)
    # Act
    severities = {i.rule.severity for i in lint_file(str(file)) if i.rule.id == rule_id}
    # Assert
    assert severities == {"warning"}


_HELPER = (
    '"""Shared by the analysis scripts."""\n'
    "import sys\n\nsys.path.insert(0, '.')\n"
    "try:\n    import tomllib\nexcept ImportError:\n    tomllib = None\n\n"
    "NAMES = ['a']\n\n\ndef read_name(index):\n    return NAMES[index]\n"
)


def test_helper_module_of_the_analysis_needs_no_main_guard(tmp_path):
    # Arrange
    root = _project(tmp_path, "research")
    # Act
    fired = _fired(root, "scripts/analysis/_read_names.py", _HELPER)
    # Assert
    assert "STX-S002" not in fired


def test_analysis_that_works_at_import_needs_a_main_guard(tmp_path):
    # Arrange
    root = _project(tmp_path, "research")
    # Act
    fired = _fired(root, _ANALYSIS, _HELPER + "\nread_name(0)\n")
    # Assert
    assert "STX-S002" in fired


def test_named_reason_in_the_header_keeps_a_utility_script_out(tmp_path):
    # Arrange
    root = _project(tmp_path, "research")
    reason = "# stx-allow-file: STX-S001 (reason: called by a shell script)\n"
    # Act
    fired = _fired(root, _ANALYSIS, reason + _PLAIN)
    # Assert
    assert "STX-S001" not in fired


@pytest.mark.parametrize(
    "rule_id", ["STX-S001", "STX-S002", "STX-S003", "STX-S005", "STX-P010"]
)
def test_script_structure_rule_stays_silent_in_scripts_of_a_package(tmp_path, rule_id):
    # Arrange
    place, source = _EXAMPLES[rule_id]
    root = _project(tmp_path, "pip")
    # Act
    fired = _fired(root, place, source)
    # Assert
    assert rule_id not in fired
