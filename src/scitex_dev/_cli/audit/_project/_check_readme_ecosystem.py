"""PS-184 — README must carry a `## SciTeX Ecosystem` section with a diagram.

A reader of one package README should see, at a glance, which SciTeX
packages it is usually used with and what crosses each boundary (a
contract, a file, a call). The README template places this section after
the interface sections and before `## Part of SciTeX`; see
``_skills/general/04_docs/06_readme-section-order.md`` and
``_skills/general/04_docs/12_where-does-this-belong.md``.

The rule fires when any of these holds:

1. no `## SciTeX Ecosystem` H2 (the older `## Role in SciTeX Ecosystem`
   heading is accepted, so existing READMEs are not double-flagged);
2. the section has no ```mermaid fence;
3. the section comes after `## Part of SciTeX`.

Severity W while the section is rolled out package by package.
"""

from __future__ import annotations

import re
from pathlib import Path

from ._readme_structure_shared import (
    RE_MERMAID_FENCE,
    SECTION_PATTERNS,
    read_readme,
)

_RE_ECOSYSTEM_H2 = re.compile(
    r"^##\s+(?:Role\s+in\s+(?:the\s+)?)?SciTeX\s+Ecosystem\s*$",
    re.MULTILINE | re.IGNORECASE,
)
_RE_NEXT_H2 = re.compile(r"^##\s+\S", re.MULTILINE)

_FIX_HINT = (
    "See _skills/general/04_docs/01_readme_template.md for the literal "
    "`## SciTeX Ecosystem` block."
)


def _ecosystem_section(text: str) -> tuple[str, int] | None:
    """Return (body, heading_offset) of the ecosystem H2, or None."""
    m = _RE_ECOSYSTEM_H2.search(text)
    if m is None:
        return None
    body_start = m.end()
    nxt = _RE_NEXT_H2.search(text, body_start)
    body_end = nxt.start() if nxt else len(text)
    return text[body_start:body_end], m.start()


def check_ps184_readme_ecosystem(repo: Path, violation_cls: type, out: list) -> None:
    """Append PS-184 when the README lacks a well-formed ecosystem section.

    Parameters
    ----------
    repo : Path
        Repository root (the dir containing `README.md`).
    violation_cls : type
        The auditor's `Violation` dataclass `(rule, where, detail)`.
    out : list
        Violations are appended in place (project-auditor convention).
    """
    readme = repo / "README.md"
    text = read_readme(readme)
    if text is None:
        return
    where = str(readme)
    section = _ecosystem_section(text)
    if section is None:
        out.append(
            violation_cls(
                "PS-184",
                where,
                "README.md has no `## SciTeX Ecosystem` section showing how "
                "this package relates to the packages it is often used with. "
                + _FIX_HINT,
            )
        )
        return
    body, offset = section
    if not RE_MERMAID_FENCE.search(body):
        out.append(
            violation_cls(
                "PS-184",
                where,
                "`## SciTeX Ecosystem` has no ```mermaid diagram of the "
                "related packages. " + _FIX_HINT,
            )
        )
    part_of = SECTION_PATTERNS["part_of_scitex"].search(text)
    if part_of is not None and part_of.start() < offset:
        out.append(
            violation_cls(
                "PS-184",
                where,
                "`## SciTeX Ecosystem` appears after `## Part of SciTeX`; "
                "move it directly before. " + _FIX_HINT,
            )
        )


# Rule definition, CO-LOCATED with its check (merged by `_rules/__init__.py`
# on the same terms as VERSION_FLAG_RULES).
#
# (code, section, message, severity, slug)
README_ECOSYSTEM_RULES: list[tuple[str, str, str, str, str]] = [
    (
        "PS-184",
        "§1",
        (
            "README.md must have a `## SciTeX Ecosystem` section, before "
            "`## Part of SciTeX`, containing a small ```mermaid diagram of "
            "the packages this one is most often used with and what crosses "
            "each edge. See _skills/general/04_docs/06_readme-section-order.md."
        ),
        "W",
        "readme-missing-ecosystem-section",
    ),
]


# EOF
