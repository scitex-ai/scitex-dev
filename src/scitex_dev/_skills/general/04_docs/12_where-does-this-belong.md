---
description: |
  [TOPIC] Where documentation belongs
  [DETAILS] One home per fact. Maps each kind of content to its single place —
  skill (agent workflow and judgement), CLI help (one command), MCP tool
  description (one tool and its arguments), Web API reference (generated from
  routes), Python docstring (one function's contract), README (user overview
  plus the SciTeX Ecosystem section), Sphinx/RTD (generated reference), ADR
  (why). States the single-source-of-truth rule and the pruning test. Use
  before adding or moving any documentation, and when `/update-docs` sweeps a
  package.
tags: [scitex-general-docs-placement]
---

# Where does this belong?

Every fact has **one** home. Pick it by who reads it and by what can generate
it. Anything else links to that home; it never restates it.

| Content | Home | Keep it to |
|---|---|---|
| Agent workflow, judgement, when to use which tool | Skill leaf `src/<pkg>/_skills/<pkg>/` | Decisions and recipes; point at `--help` / docstrings for signatures and flags |
| Usage of one command | CLI `--help` (click `help=` / `epilog=`) | That command's flags and one example |
| What one MCP tool does, its arguments | MCP tool description (docstring + typed signature) | One or two sentences; the schema comes from the signature |
| HTTP endpoints | OpenAPI generated from the route code | Never a hand-written endpoint table |
| Contract of one function or class | Python docstring | Args, returns, raises, one example; Sphinx autoapi renders it |
| What the package is, why, quick start, interfaces, ecosystem | `README.md` | User-facing overview; links to RTD for reference |
| Reference and tutorials | Sphinx / Read the Docs | Generated from docstrings and CLI help; hand-written pages only for concepts |
| Why a design decision was made | ADR under `docs/adr/` | See [05_adr.md](05_adr.md) |
| A rule every agent needs on every task | Startup policy (`AGENTS.md` / `CLAUDE.md`) | See [../03_interface/06_choosing-the-surface.md](../03_interface/06_choosing-the-surface.md) |

## Single source of truth

1. **Generate from code where possible**: autoapi from docstrings, CLI
   reference from click, MCP schema from the signature, OpenAPI from routes,
   rule tables from the rule registry.
2. **Never write the same text in two places.** The second place links to
   the first. A copied signature, flag list or env-var table is stale the day
   the code changes.
3. **Prefer a command over a copy.** In a skill, write
   `<pkg> dev list-python-apis -v`, `<pkg> mcp list-tools -vv` or
   `<pkg> <cmd> --help` instead of pasting their output.

## Pruning test (run on every docs sweep)

- A skill leaf that only restates README, `--help` or a docstring: shrink it to
  a pointer, or delete it if the skill template does not require it.
- Two leaves on the same topic: merge them; keep the lower number.
- A claim no code path supports any more: fix it, or delete it.
  [../05_development/22_documentation-drift.md](../05_development/22_documentation-drift.md)
  says how to check.

## README: the ecosystem section

Every README carries `## SciTeX Ecosystem` (audit **PS-184**): a small mermaid
diagram of the 2-5 packages this one is most often used with, plus one line per
edge saying what crosses it (a contract, a file, a call). See
[06_readme-section-order.md](06_readme-section-order.md) and the literal
template in [01_readme_template.md](01_readme_template.md).
