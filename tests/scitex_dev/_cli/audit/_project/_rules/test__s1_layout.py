"""Tests for `_s1_layout.py`: each README rule's slug names what its check detects.

The registry once labelled PS-113 (icon footer) `readme-banned-emoji`,
PS-115 (Part of SciTeX opener) `readme-missing-architecture`, and so on:
the slug, which every audit line prints, described a different rule. This
test binds name to behaviour. For each rule it starts from a README that
passes every README check, applies ONE mutation, and asserts that (a) the
rule fires on the mutated README and (b) the registry slug is the one that
describes that mutation. Real files in tmp_path; no mocks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from scitex_dev._cli.audit._project._check_readme_sections import (
    check_readme_sections,
)
from scitex_dev._cli.audit._project._check_readme_structure import (
    check_readme_structure,
)
from scitex_dev._cli.audit._project._rules import RULES

_BADGES = (
    "<!-- scitex-badges:start -->\n"
    '<p align="center">\n'
    '  <a href="https://pypi.org/project/demo/"><img src="https://img.shields.io/pypi/v/demo?label=pypi" alt="pypi"></a>\n'
    '  <a href="https://demo.readthedocs.io/"><img src="https://img.shields.io/readthedocs/demo?label=docs" alt="docs"></a>\n'
    "</p>\n"
    '<p align="center">\n'
    '  <a href="https://codecov.io/gh/o/demo"><img src="https://img.shields.io/codecov/c/github/o/demo/develop?label=cov" alt="cov"></a>\n'
    "</p>\n"
    "<!-- scitex-badges:end -->\n"
)

_GOOD = (
    "# demo\n\n"
    '<p align="center"><img src="docs/scitex-logo-blue-cropped.png" alt="SciTeX" width="400"></p>\n\n'
    + _BADGES
    + "\n---\n\n"
    "## Problem and Solution\n\n"
    "| # | Problem | Solution |\n|---|---|---|\n"
    "| 1 | **Slow** loads take minutes. | **Fast** loads take seconds. |\n\n"
    "## Quick Start\n\n```python\nimport demo\n```\n\n"
    '## Installation\n\n```bash\nuv pip install "demo[all]"\n```\n\n'
    "## Architecture\n\n```mermaid\nflowchart LR\n  a --> b\n```\n\n"
    '<p align="center"><sub><b>Figure 1.</b> Flow.</sub></p>\n\n'
    "## Four Interfaces\n\n<details>\n<summary>Python API</summary>\n\nx\n\n</details>\n\n"
    "## Part of SciTeX\n\n"
    "`demo` is part of [**SciTeX**](https://scitex.ai).\n\n"
    ">Four Freedoms for Research\n>\n"
    ">0. The freedom to **run** your research anywhere — your machine, your terms.\n"
    ">1. The freedom to **study** how every step works — from raw data to final manuscript.\n"
    ">2. The freedom to **redistribute** your workflows, not just your papers.\n"
    ">3. The freedom to **modify** any module and share improvements with the community.\n"
    ">\n"
    ">AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.\n\n"
    "---\n\n"
    '<p align="center"><a href="https://scitex.ai"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a></p>\n'
)


@dataclass
class _V:
    rule: str
    where: str
    detail: str


def _fired(tmp_path: Path, text: str) -> set[str]:
    (tmp_path / "README.md").write_text(text, encoding="utf-8")
    out: list = []
    check_readme_sections(tmp_path, _V, out)
    check_readme_structure(tmp_path, _V, out)
    return {v.rule for v in out}


# (code, expected slug, mutation applied to the passing README)
_CASES = [
    (
        "PS-107",
        "readme-missing-h2-sections",
        lambda t: t.replace("## Installation", "## Setup"),
    ),
    (
        "PS-111",
        "readme-personal-email",
        lambda t: t + "\nContact ywatanabe@scitex.ai\n",
    ),
    (
        "PS-112",
        "readme-missing-logo",
        lambda t: t.replace("scitex-logo-blue-cropped.png", "banner.png"),
    ),
    (
        "PS-113",
        "readme-missing-icon-footer",
        lambda t: t.replace("scitex-icon-navy-inverted.png", "footer.png"),
    ),
    (
        "PS-114",
        "readme-problem-solution-not-table",
        lambda t: t.replace("|---|---|---|\n", ""),
    ),
    (
        "PS-115",
        "readme-part-of-scitex-opener-missing",
        lambda t: t.replace(
            "is part of [**SciTeX**](https://scitex.ai)", "belongs to SciTeX"
        ),
    ),
    (
        "PS-116",
        "readme-deprecated-interfaces-callout",
        lambda t: t.replace(
            "## Four Interfaces\n", "## Four Interfaces\n\n> **Interfaces:** Python\n"
        ),
    ),
    (
        "PS-117",
        "readme-duplicate-badge-block",
        lambda t: t.replace(
            "## Quick Start",
            '<p align="center"><img src="https://img.shields.io/pypi/v/demo"></p>\n\n## Quick Start',
        ),
    ),
    (
        "PS-118",
        "readme-interface-header-banned-descriptor",
        lambda t: t.replace(
            "<summary>Python API</summary>",
            "<summary>Python API — for AI Agents</summary>",
        ),
    ),
    (
        "PS-119",
        "readme-scitex-users-install-hint",
        lambda t: t + "\n> **SciTeX users**: pip install scitex includes this.\n",
    ),
    (
        "PS-123",
        "readme-full-reference-link-bare-rtd-root",
        lambda t: t.replace(
            "\nx\n", "\n[Full API reference](https://demo.readthedocs.io/)\n"
        ),
    ),
    (
        "PS-132",
        "readme-modules-section",
        lambda t: t.replace(
            "## Part of SciTeX", "## Modules\n\nx\n\n## Part of SciTeX"
        ),
    ),
    (
        "PS-141",
        "readme-missing-demo-or-visual",
        lambda t: t.replace("## Quick Start", "## Usage"),
    ),
    (
        "PS-143",
        "readme-section-order",
        lambda t: (
            t.replace("## Installation", "## Installation-tmp")
            .replace("## Part of SciTeX", "## Installation\n\nx\n\n## Part of SciTeX")
            .replace("## Installation-tmp", "## Prerequisites")
        ),
    ),
    (
        "PS-152",
        "readme-split-problem-solution",
        lambda t: t.replace("## Problem and Solution", "## Problem"),
    ),
]


def test_baseline_readme_passes_every_readme_check(tmp_path):
    # Arrange
    text = _GOOD
    # Act
    fired = _fired(tmp_path, text)
    # Assert
    assert fired == set()


@pytest.mark.parametrize("code,slug,mutate", _CASES, ids=[c[0] for c in _CASES])
def test_rule_fires_on_its_mutation(tmp_path, code, slug, mutate):
    # Arrange
    text = mutate(_GOOD)
    # Act
    fired = _fired(tmp_path, text)
    # Assert
    assert code in fired


@pytest.mark.parametrize("code,slug,mutate", _CASES, ids=[c[0] for c in _CASES])
def test_registry_slug_names_that_behaviour(code, slug, mutate):
    # Arrange
    rule = RULES[code]
    # Act
    registered = rule.slug
    # Assert
    assert registered == slug


# EOF
