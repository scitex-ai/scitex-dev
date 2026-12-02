---
description: |
  [TOPIC] Docs Readme Template
  [DETAILS] Literal copy-paste README.md skeleton for a SciTeX package: header, badge block (PS-167), Problem and Solution, Quick Start, Installation, Architecture, Interfaces, SciTeX Ecosystem diagram (PS-184), Part of SciTeX and footer, with the audit rules that enforce each part.
tags: [scitex-general-docs-readme-template]
---

# Canonical SciTeX README Template

Literal template for every SciTeX package README.md. Replace `<PACKAGE>`
(distribution name, e.g. `scitex-io`), `<MODULE>` (import name, e.g.
`scitex_io`), `<OWNER>/<REPOSITORY>` (the actual GitHub identity),
and `<TAGLINE>` (one-line value proposition) before
committing. Substitute the checked-in workflow filenames, actual interface
commands/URLs and declared license as well. The audit rules PS-107 / PS-109 / PS-110 / PS-111 / PS-112 /
PS-133 / **PS-167 (badge layout)** enforce the load-bearing parts of
this template.

**Reference implementation (canonical)**:

- `~/proj/scitex-agent-container/README.md` — current canonical layout
  for the badge block (markers + two centered rows; see PS-167).

**Secondary reference implementations** (older worked examples):

- `~/proj/figrecipe/README.md`
- `~/proj/newb/README.md`

## Header order (load-bearing)

```
# <PACKAGE>
<centered logo>            (width=400, docs/scitex-logo-blue-cropped.png)
<centered tagline>         (<b>...</b>)
<centered Full Doc · pip>  (anchor + <code>)
<centered badges>          (figrecipe form: <p align="center"> with <a><img></a>)
[optional > blockquote]    (one-line build/auth disclaimer)
---
## Problem and Solution
```

The badges go **just below the Full-Documentation line**, NOT above.
Use the centered HTML form (`<p align="center"> ... <a href=...><img
src=...></a> ... </p>`) — NOT the left-aligned `[![…]]()` markdown
form. Inline images render as a row, centered.

## Literal template

Section order follows [06_readme-section-order](06_readme-section-order.md):
Problem and Solution → Quick Start / Demo → Installation → Architecture →
Interfaces → SciTeX Ecosystem → Part of SciTeX. PS-143 checks the order of
the core sections; PS-184 checks that the ecosystem section exists, has a
mermaid diagram and precedes Part of SciTeX. Replace every placeholder
and validate the actual content; the schematic below does not establish a
package's architecture.

The badge block uses the **canonical SAC layout** (PS-167):

- Order of preamble: H1 → centered logo → centered **tagline**
  (`<p align="center"><b>...</b></p>`) → centered Full-Doc + install
  line → badge block.
- Badge block is wrapped in `<!-- scitex-badges:start -->` … `<!--
  scitex-badges:end -->` markers (the markers WRAP the rows, never
  the other way around — embedding `<!-- scitex-badges:start -->`
  inside a `<p align="center">` is a PS-167 violation).
- The block contains **exactly two** `<p align="center">` rows:
  - **Row 1 — package-metadata badges**: `pypi`, `python`, `docs`. The
    `docs` badge is `img.shields.io/readthedocs/<PACKAGE>` (PS-163); a
    package without Read the Docs uses its docs-workflow status badge.
  - **Row 2 — CI/health badges**: `tests`, `install-check`,
    `quality`, `cov`.
- Every badge image is served from `img.shields.io/...` (so it can
  carry an explicit `?label=<short>` — see PS-166's allowed
  vocabulary: `pypi`, `python`, `docs`, `tests`, `install-check`,
  `quality`, `cov`). Raw `github.com/.../badge.svg`,
  `readthedocs.org/projects/.../badge`, and `badge.fury.io` forms
  are PS-167 violations because they cannot carry a short label.

````markdown
# <PACKAGE> (<code><PACKAGE></code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-logo-blue-cropped.png" alt="SciTeX" width="400">
  </a>
</p>

<p align="center"><b><TAGLINE></b></p>

<p align="center">
  <a href="https://<PACKAGE>.readthedocs.io/">Full Documentation</a> · <code>uv pip install '<PACKAGE>[all]'</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/<PACKAGE>/"><img src="https://img.shields.io/pypi/v/<PACKAGE>?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/<PACKAGE>/"><img src="https://img.shields.io/pypi/pyversions/<PACKAGE>?label=python" alt="python"></a>
  <a href="https://<PACKAGE>.readthedocs.io/"><img src="https://img.shields.io/readthedocs/<PACKAGE>?label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/<OWNER>/<REPOSITORY>/actions/workflows/<TEST_WORKFLOW>"><img src="https://img.shields.io/github/actions/workflow/status/<OWNER>/<REPOSITORY>/<TEST_WORKFLOW>?branch=develop&label=tests" alt="tests"></a>
  <a href="https://github.com/<OWNER>/<REPOSITORY>/actions/workflows/<IMPORT_WORKFLOW>"><img src="https://img.shields.io/github/actions/workflow/status/<OWNER>/<REPOSITORY>/<IMPORT_WORKFLOW>?branch=develop&label=install-check" alt="install-check"></a>
  <a href="https://github.com/<OWNER>/<REPOSITORY>/actions/workflows/<QUALITY_WORKFLOW>"><img src="https://img.shields.io/github/actions/workflow/status/<OWNER>/<REPOSITORY>/<QUALITY_WORKFLOW>?branch=develop&label=quality" alt="quality"></a>
  <a href="https://codecov.io/gh/<OWNER>/<REPOSITORY>"><img src="https://img.shields.io/codecov/c/github/<OWNER>/<REPOSITORY>/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **<key>** <describe problem 1 and its impact> | **<key>** <describe solution 1 and its benefit> |
| 2 | **<key>** <describe problem 2 and its impact> | **<key>** <describe solution 2 and its benefit> |
| 3 | **<key>** <describe problem 3 and its impact> | **<key>** <describe solution 3 and its benefit> |

## Quick Start

```python
from <MODULE> import <api>
# minimal end-to-end example
```

## Installation

> **Recommended**: `uv pip install '<PACKAGE>[all]'` —
> Use the package's declared extras and a normal dependency resolver.
> The block below shows equivalent uv and pip installation requests; elapsed
> time depends on the selected package set and environment.

```bash
uv pip install '<PACKAGE>[all]'

# Plain pip also works
pip install '<PACKAGE>[all]'
```

## Architecture

Replace this schematic with the package's actual input, processing and output.
Check the flow against its source before publishing the README.

```mermaid
flowchart LR
    Input["<INPUT>"] --> Package["<PACKAGE>"]
    Package --> Output["<OUTPUT>"]
```

<p align="center"><sub><b>Figure 1.</b> <DESCRIBE_ACTUAL_FLOW></sub></p>

## Five Interfaces

| Interface | Actual package entry point |
|---|---|
| Python API | `<MODULE>` |
| CLI | `<CLI>` |
| MCP | `<MCP_COMMAND>` |
| Web API | `<WEB_API_URL>`, or explicitly unavailable |
| Skills | `<SKILL_NAMESPACE>` |

<p align="center"><sub><b>Table 1.</b> <DESCRIBE_ACTUAL_INTERFACES></sub></p>

## SciTeX Ecosystem

```mermaid
flowchart LR
    Upstream["<UPSTREAM_PACKAGE>"] -->|<WHAT_CROSSES>| This["<b><PACKAGE></b>"]
    This -->|<WHAT_CROSSES>| Downstream["<DOWNSTREAM_PACKAGE>"]
```

<p align="center"><sub><b>Figure 2.</b> <PACKAGE> and the packages it is most often used with.</sub></p>

- **<UPSTREAM_PACKAGE>** — <who owns what across this edge>.
- **<DOWNSTREAM_PACKAGE>** — <who owns what across this edge>.

## Part of SciTeX

`<PACKAGE>` is part of [**SciTeX**](https://scitex.ai).

>Four Freedoms for Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>License: `<LICENSE>` — use the package's actual declared license.

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>
````

## Audit Rules That Enforce This Template

Inspect the current per-rule severity and report from
`scitex dev ecosystem audit-project <pkg>`; a convention table alone does not
establish the command's exit status or full audit acceptance.

| Code  | Enforces                                                        |
|-------|-----------------------------------------------------------------|
| PS-106 | Coverage badge present in first ~4 KB                           |
| PS-141 / PS-142 | Demo/Quick Start and Architecture sections share a requirement for at least one real visual |
| PS-143 | Relative section order follows the section-order guide |
| PS-107 | Required section checks: Installation, Interfaces and Part of SciTeX; Quick Start is optional in the current implementation |
| PS-109 | PyPI version badge present in first ~4 KB                       |
| PS-110 | Four Freedoms for Research blockquote present                   |
| PS-111 | Banned personal email `ywatanabe@scitex.ai` not present         |
| PS-112 | SciTeX logo image present in first ~4 KB                        |
| PS-133 | Badges block placed below the Full-Doc line in the centered `<p align="center">` form (figrecipe-style); not above the logo and not in `[![…]]()` markdown form |
| PS-166 | Every shields.io badge uses one of the short labels `pypi`, `python`, `docs`, `tests`, `install-check`, `quality`, `cov` |
| PS-167 | Badge block uses `<!-- scitex-badges:start -->`...`:end -->` markers wrapping exactly TWO `<p align="center">` rows (metadata + CI), with every image from `img.shields.io/...` |
| PS-184 | `## SciTeX Ecosystem` present, contains a ```mermaid diagram, and precedes `## Part of SciTeX` |

## Workflow status badges — use `?label=...` short labels

Use the package's actual workflow filename and branch. The literal template
uses shields.io with explicit short labels; do not invent a workflow merely to
match a copied badge URL:

```html
<a href="https://github.com/<owner>/<PACKAGE>/actions/workflows/<TEST_WORKFLOW>">
  <img src="https://img.shields.io/github/actions/workflow/status/<owner>/<PACKAGE>/<TEST_WORKFLOW>?branch=develop&label=tests"
       alt="tests">
</a>
```

The URL identifies the checked-in workflow; its short label controls the
badge text. Inspect the current PS-164 workflow rules and the leaf's existing
wrapper before choosing a filename.

## Acceptable Variants

- Logo path: either `docs/scitex-logo-blue-cropped.png` or
  `docs/assets/images/scitex-logo-blue-cropped.png` (both occur in
  the wild). Banner variants (`scitex-logo-banner.png`) are also
  acceptable as long as the basename starts with `scitex-logo`.
- Quick Start heading: `## Quick Start` or `## Quickstart` (both
  pass PS-107).
- The canonical badge block uses shields.io. A lower-level presence check
  recognizing another badge host does not mean it satisfies PS-167 layout.
- `import` idiom in code blocks: both `import scitex` and
  `import scitex as stx` are acceptable. Pick one and stay
  consistent within a single README.
