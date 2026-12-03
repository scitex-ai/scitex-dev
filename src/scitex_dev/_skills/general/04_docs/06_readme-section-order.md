---
description: |
  [TOPIC] README Standard Section Order
  [DETAILS] The canonical top-to-bottom section order for every SciTeX package README — H1, logo, tagline, quick links, badges, Problem/Solution, Quick Start, Installation, How it works / Architecture, N Interfaces, Lint Rules, Claude Code hook, SciTeX Ecosystem (mermaid diagram of related packages, PS-184), Part of SciTeX with its required opener and Four Freedoms blockquote. Use when scaffolding a new README or checking section ordering.
tags: [scitex-general-docs-readme]
---

# README Standard Section Order (SciTeX)

## Standard Section Order

Every SciTeX package README follows this structure:

```markdown
# package-name

[Centered SciTeX logo]

**One-line tagline**

[Quick links: Documentation · pip install — centered]

[Badges: PyPI, Docs, Tests, License] ← placed JUST ABOVE the `---`
separator (not under the H1). The header reads top-to-bottom as
identity (logo + tagline + install link) → CI status (badges) → content.

---

## Problem and Solution                ← one combined H2; table layout
<details><summary>Supported Formats / Feature Table</summary></details>
## Quick Start                          ← top-level, tight runnable demo
## Installation                         ← one `uv pip install pkg[all]` line
## How it works (or `## Architecture`)  ← subsections explaining design;
                                          one diagram here is enough
                                          (PS-141 / PS-142)
## <N> Interfaces (Python · CLI · MCP · Skills · HTTP optional)
  ← All four interface blocks MAY be collapsed `<details>` — no longer
    required to have at least one `<details open>` (PS-131 relaxed).
    NO standalone `## Modules` H2 either (PS-132; duplicates autoapi
    and drifts).
## Lint Rules (if applicable)
## Claude Code Integration as a Hook (if applicable)
## SciTeX Ecosystem                     ← required (PS-184): mermaid diagram
                                          of the 2-5 closely related packages
## Part of SciTeX

**Required first sentence** (PS-115):

`<package>` is part of [**SciTeX**](https://scitex.ai).

Do NOT use the older `> **SciTeX users**: ...` blockquote form (PS-119).

[Four Freedoms blockquote — always present]

---

[Centered SciTeX icon footer]

```

## `## SciTeX Ecosystem` (required, PS-184)

Shows how this package relates to the packages it is most often used with.
Keep it small: one mermaid flowchart, this package highlighted, 2-5
neighbours, each edge labelled with what crosses it (a contract, a file, a
call). Below the diagram, one bullet per neighbour saying who owns what.
State the dependency direction honestly; "no import" is worth saying when a
boundary is deliberate.

````markdown
## SciTeX Ecosystem

```mermaid
flowchart LR
    writer["scitex-writer"] -->|manuscript PDF| this["<b>this package</b>"]
    this -->|report JSON| viewer["scitex-viewer"]
```

- **scitex-writer** owns the manuscript; this package only reads its PDF.
- **scitex-viewer** renders the report; it does not import this package.
````

An `import scitex as stx` snippet belongs here only when it shows real
synergy: at least two SciTeX modules combined for a result neither gives
alone. Otherwise omit it.
