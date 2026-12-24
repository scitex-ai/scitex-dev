# SciTeX Dev (<code>scitex-dev</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="80">
  </a>
</p>

<p align="center"><b>Shared developer utilities for the SciTeX ecosystem: audits, linter, skills and hooks that every leaf package plugs into.</b></p>

<p align="center">
  <a href="https://scitex-dev.readthedocs.io/">Full Documentation</a> · <code>uv pip install "scitex-dev[all]"</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-dev/"><img src="https://img.shields.io/pypi/v/scitex-dev?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-dev/"><img src="https://img.shields.io/pypi/pyversions/scitex-dev?label=python" alt="python"></a>
  <a href="https://scitex-dev.readthedocs.io/"><img src="https://img.shields.io/readthedocs/scitex-dev?label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/scitex-ai/scitex-dev/actions/workflows/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-dev/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://github.com/scitex-ai/scitex-dev/actions/workflows/import-smoke-on-ubuntu-py3-12.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-dev/import-smoke-on-ubuntu-py3-12.yml?branch=develop&label=install-check" alt="install-check"></a>
  <a href="https://github.com/scitex-ai/scitex-dev/actions/workflows/scitex-dev-quality-audit-on-ubuntu-latest.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-dev/scitex-dev-quality-audit-on-ubuntu-latest.yml?branch=develop&label=quality" alt="quality"></a>
  <a href="https://codecov.io/gh/scitex-ai/scitex-dev"><img src="https://img.shields.io/codecov/c/github/scitex-ai/scitex-dev/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **Drift** — dozens of packages slowly diverge in layout, README, CLI, MCP and skills conventions. | **One audit** — `scitex-dev ecosystem audit-all <pkg>` runs every auditor on a package and returns one exit code. |
| 2 | **Stale rules** — a lint rule kept apart from the API it checks still points at a renamed function months later. | **Federated rules** — each package ships its own rules through entry points; scitex-dev only dispatches them. |
| 3 | **Hidden skills** — agent skills live in many repositories, so agents cannot find them. | **One installer** — `scitex-dev dev skills install` collects the skills of every installed package. |
| 4 | **Risky renames** — `sed -i` across many repositories breaks imports, docs and symlinks. | **Previewed rename** — `scitex-dev rename-symbols --dry-run` shows content, path and symlink changes before applying them. |

## Quick Start

```bash
# Audit one package checkout (exit 0 = no unresolved failure)
scitex-dev ecosystem audit-all scitex-io --path ~/proj/scitex-io

# Lint scripts with every installed package's rules
scitex-dev linter validate-files scripts/

# Preview installing every installed package's skills
scitex-dev dev skills install --dry-run
scitex-dev dev skills sync --check   # do agents see the installed versions?
```

## Installation

```bash
uv pip install "scitex-dev[all]"
```

Requires Python >= 3.9. The base install (`pip install scitex-dev`) already
contains the CLI, MCP server, linter and skills installer; `[all]` adds the
test and documentation toolchain for working on scitex-dev itself.
Configuration lives in `~/.scitex/dev/config.yaml` or
`<git-root>/.scitex/dev/config.yaml`; `scitex-dev show-config` prints what is
resolved. See the [configuration skill](src/scitex_dev/_skills/scitex-dev/12_config.md).

## Architecture

```mermaid
flowchart LR
    leaves["leaf packages<br/>(pyproject entry points)"]
    leaves -->|scitex_dev.linter.plugins| linter["linter"]
    leaves -->|scitex_dev.audit.project| audit["ecosystem audit-*"]
    leaves -->|scitex_dev.gate.checks| gate["gate"]
    leaves -->|scitex_dev.skills<br/>scitex_dev.docs| skills["dev skills / docs"]
    leaves -->|scitex_dev.hooks| hooks["dev hooks"]
    linter --> findings["findings + exit code"]
    audit --> findings
    gate --> findings
    skills --> store[("~/.scitex/skills/&lt;pkg&gt;/")]
    hooks --> harness["Claude / Hermes<br/>hook config"]
```

<p align="center"><sub><b>Figure 1.</b> Leaf packages declare rules, checks, skills and hooks as entry points; scitex-dev discovers and dispatches them.</sub></p>

scitex-dev owns the dispatchers and the cross-package audit rules (`PS-*`,
`PA-*`, `SK-*`). A rule about one package's API ships in that package, so a
rename, its rule and its test land in one pull request. Audit details:
[interface-audit skill](src/scitex_dev/_skills/scitex-dev/39_interface-audit.md).

## Five Interfaces

<details>
<summary><strong>Python API</strong> — <code>import scitex_dev</code></summary>

<br>

```python
from scitex_dev import list_versions, search, preview_rename
from scitex_dev import Result, ErrorCode, supports_return_as   # LLM-friendly results
from scitex_dev.ecosystem import list_skills, get_skill
from scitex_dev.project import resolve_project

list_versions()
search("save figure")
preview_rename(pattern="old_name", replacement="new_name", directory=".")
```

**[Full API reference](https://scitex-dev.readthedocs.io/en/latest/api.html)** · `scitex-dev list-python-apis`

</details>

<details open>
<summary><strong>CLI</strong> — <code>scitex-dev</code> (or <code>scitex dev</code> with the umbrella)</summary>

<br>

```bash
scitex-dev ecosystem list --versions            # packages and versions
scitex-dev ecosystem audit-all scitex-io        # all auditors, one exit code
scitex-dev linter list-rules-all                # rules from every plugin
scitex-dev gate --list                          # registered submission checks
scitex-dev rename-symbols old new --dry-run     # previewed bulk rename
scitex-dev docs search "save figure"            # search installed docs and APIs
scitex-dev --help-recursive                     # every command
```

Leaf packages can also contribute agent hooks; install one provider's checks
into a harness config with `scitex-dev dev hooks install --provider <pkg>
--harness claude --config .claude/settings.local.json --dry-run`.

</details>

<details>
<summary><strong>MCP Server</strong> — <code>scitex-dev mcp start</code></summary>

<br>

```bash
scitex-dev mcp start        # stdio server
scitex-dev mcp list-tools   # tool list
scitex-dev mcp install      # client setup snippet
```

</details>

<details>
<summary><strong>Skills</strong> — <code>scitex-dev dev skills get scitex-dev</code></summary>

<br>

```bash
scitex-dev dev skills list --package scitex-dev
scitex-dev dev skills get scitex-dev SKILL
scitex-dev dev skills install --dry-run
```

Without `--directory`, `install` builds `~/.scitex/skills/<pkg>/{public,private}/`
and links each skill into `~/.claude/skills/` and `~/.codex/skills/`.
scitex-dev also hosts the ecosystem-wide `general` and `scientific` skills,
including the README template this file follows. Start at
[SKILL.md](src/scitex_dev/_skills/scitex-dev/SKILL.md).

</details>

<details>
<summary><strong>Web API</strong> — none</summary>

<br>

scitex-dev has no public Web API. `scitex-dev gui` serves a local ecosystem
dashboard.

</details>

## SciTeX Ecosystem

```mermaid
flowchart LR
    io["scitex-io"] -->|STX-I lint rules<br/>linter plugin| dev["<b>scitex-dev</b>"]
    session["scitex-session"] -->|STX-S lint rules<br/>linter plugin| dev
    clew["scitex-clew"] -->|submission checks<br/>gate plugin| dev
    sac["scitex-agent-container"] -->|agent hooks, jobs<br/>entry points| dev
    dev -->|ECOSYSTEM registry,<br/>scitex dev routing| umbrella["scitex (umbrella)"]
```

<p align="center"><sub><b>Figure 2.</b> scitex-dev and the packages it is most often used with.</sub></p>

- **scitex-io** owns the file-I/O lint rules (`STX-I*`) and registers them on `scitex_dev.linter.plugins`; scitex-dev runs them.
- **scitex-session** owns the `@session` structure rules (`STX-S*`), registered the same way.
- **scitex-clew** owns its provenance submission checks and registers them on `scitex_dev.gate.checks`; `scitex-dev gate` aggregates them.
- **scitex-agent-container** registers agent hooks (`scitex_dev.hooks`) and scheduled jobs (`scitex_dev.jobs`); scitex-dev installs and schedules them.
- **scitex** (umbrella) reads scitex-dev's `ECOSYSTEM` registry to mount its subcommands, so `scitex dev ...` reaches this CLI.

Every leaf above also registers its skills and docs on `scitex_dev.skills` and
`scitex_dev.docs`, which is how `dev skills install` and `docs search` find them.

## Part of SciTeX

`scitex-dev` is part of [**SciTeX**](https://scitex.ai).

The SciTeX system follows the Four Freedoms for Scientific Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Scientific Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>
