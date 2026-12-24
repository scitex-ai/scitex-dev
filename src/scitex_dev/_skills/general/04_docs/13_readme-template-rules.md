---
description: |
  [TOPIC] Docs Readme Template Rules
  [DETAILS] Which audit rule enforces which part of the README template, the short labels of the workflow badges, and the variants that are accepted. Use when a README finding of `audit-project` is not clear, or when a badge or heading differs from the template.
tags: [scitex-general-docs-readme-template-rules]
---

# Rules for the README Template

> The template itself: [01_readme_template.md](01_readme_template.md).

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
| PS-110 | Four Freedoms for Scientific Research blockquote present                   |
| PS-111 | Banned personal email `ywatanabe@scitex.ai` not present         |
| PS-112 | SciTeX logo image present in first ~4 KB                        |
| PS-133 | Badges block placed below the Full-Doc line in the centered `<p align="center">` form; not above the logo and not in `[![…]]()` markdown form. The same id also reports a missing `CLA.md`; the message says which |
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

- Icon path: either `docs/scitex-icon-navy-inverted.png` or
  `docs/assets/images/scitex-icon-navy-inverted.png` (both occur in
  use). Use the navy-inverted round snake icon in the header and footer.
- Quick Start heading: `## Quick Start` or `## Quickstart` (both
  pass PS-107).
- The canonical badge block uses shields.io. A lower-level presence check
  recognizing another badge host does not mean it satisfies PS-167 layout.
- `import` idiom in code blocks: both `import scitex` and
  `import scitex as stx` are acceptable. Pick one and stay
  consistent within a single README.
