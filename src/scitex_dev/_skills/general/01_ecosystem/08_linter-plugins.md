---
description: |
  [TOPIC] Linting Across the Ecosystem
  [DETAILS] How SciTeX lint rules are physically distributed: each package ships the rules that enforce *its own* API, and `scitex-dev linter` (the engine, formerly `scitex-linter`) aggregates them at runtime via Python entry points. Result — one CLI surface across the ecosystem, but rules live next to the API they enforce, so a rename or deprecation can land in a single PR. Covers the entry-point group, the `get_plugin()` contract, the `requires=` runtime gate, doc-block linting (`.md`/`.rst`), and the `scitex-dev linter sweep` ecosystem-wide sweep.
  [WHEN] Adding a new lint rule, shipping a new package, debugging why a rule does or doesn't fire, or wiring lint into CI.
tags: [scitex-general-ecosystem-linter-plugins]
---

# Linting Across the Ecosystem

Lint rules are **owned by the package whose API they enforce**, not by `scitex-dev`. The engine in `scitex-dev` only aggregates them.

## The split

| Concern | Lives in | Reason |
|---|---|---|
| Engine (the DISPATCHER): `Rule` dataclass, AST framework, `lint_source`, plugin loader, CLI, severity machinery, pragmas (`# stx-allow`, file-level `# stx-allow-file`), rule **scopes**, required **capabilities** | `scitex-dev` (`scitex_dev.linter`) | Most-depended-on dev tool — every leaf can plug in without circular deps. |
| Rules + their AST checkers (e.g. P006 `scatter(..., s=...)`, IO001 `np.save → stx.io.save`) | The package whose API they discuss (`figrecipe._linter_plugin`, `scitex_io._linter_plugin`, …) | Rule and API change in lockstep — a rename breaks both at the same PR. |

When `scitex-dev linter` runs, it discovers every package that registers a plugin and merges the rule set. Users see a single rule list (`scitex-dev linter list-rules-all`); they don't care which package produced which rule.

## How a package ships rules

### 1. Write a `_linter_plugin.py` that exposes `get_plugin()`

```python
# src/<pkg>/_linter_plugin.py

def get_plugin():
    from scitex_dev.linter._rules._base import Rule
    # Legacy fallback while the soft-migration window is open:
    # `from scitex_linter._rules._base import Rule` also works today.

    P006 = Rule(
        id="STX-P006",
        severity="warning",
        category="plot",
        message="`scatter(..., s=...)` — drop `s=`; SciTeX style sizes markers automatically",
        suggestion="Remove the `s=` kwarg.",
        requires="figrecipe",          # gated to runs where figrecipe is installed
    )

    return {
        "rules":      [P006],
        "call_rules": {(None, "savefig"): P006},   # optional: pattern-keyed table
        "axes_hints": {"scatter": P006},           # optional: ax-method hints
        "checkers":   [],                          # optional: NodeVisitor classes
    }
```

The `checkers` list lets you ship richer AST visitors (e.g. multi-kwarg detection). Each class needs `__init__(source_lines, config)`, a `.issues` list, and a `.category` attribute. See `figrecipe/src/figrecipe/_linter_plugin.py` for a working example.

### 2. Declare the entry point in `pyproject.toml`

```toml
[project.entry-points."scitex_dev.linter.plugins"]
figure = "figrecipe._linter_plugin:get_plugin"
```

The name (`figure` here) is arbitrary but should be unique across the ecosystem. The engine **also** reads the legacy group `scitex_linter.plugins` for the duration of the soft-migration window — projects don't need to re-register on day one.

### 3. Reinstall (`pip install -e .`) — entry points only refresh on install

`scitex-dev linter list-rules-all` should now show the new rule.

## Conflicting installation metadata

Duplicate provider declarations still abort linter and project-auditor discovery;
the engine does not silently choose a wheel over an editable record. Errors name
both declarations and their dist-info/egg-info locations when importlib metadata
provides them. Injected entry points and other metadata implementations may report
`metadata: <unavailable>`. Inspect the named records and the interpreter's package
installation before repairing a stale environment; do not delete a record solely
because it appears in this error.

## Rule conventions

- **`id`** — `STX-<CAT><NNN>` where `<CAT>` is the namespace (`P` plot, `IO` i/o, `S` structure, `FM` figure-mm, `I` import, `PA` path, `ST` stats, `EH` error-handling). Allocate ids in the namespace owned by the package whose API the rule enforces; avoid colliding with engine-shipped ids.
- **`severity`** — `error` blocks CI; `warning` is the default for lints that flag a real anti-pattern; `info` is a suggestion ("consider X instead").
- **`requires`** — name of the runtime package that must be importable for the rule to fire. Used to suppress noise on machines where the relevant dep isn't installed (e.g. P006 only fires when `figrecipe` is present).
- **`scope`** — WHERE the rule may fire (see [Rule scopes](#rule-scopes-and-required-capabilities)). Default `""` = every linted file.
- **`message`** — one line, present tense, names the offending construct.
- **`suggestion`** — one line, names the replacement. End with a period.

## Rule scopes and required capabilities

Two engine guarantees every leaf plugin shares, so no leaf re-implements them
(import from `scitex_dev.linter.spi`; scitex-dev >= 0.63.0):

**`Rule.scope`** — one false-positive gate, applied by the engine to engine
call rules AND plugin checkers alike, after the whole module is visited:

| `scope` | Fires in |
|---|---|
| `""` (`SCOPE_ANY`, default) | every linted file |
| `"research-script"` (`SCOPE_RESEARCH_SCRIPT`) | research scripts only: a module declaring `@stx.session` / `@stx.module`, or a file under a `script_dirs` entry (`scripts/`) of a `project-type: research` project. Never test files, never library code without an entry point. `spi.is_research_script()` is the same predicate. |

A rule for "research code must not bypass the API" (raw `open()`,
`Path.write_text`, `shutil.copy`, ...) declares
`scope=SCOPE_RESEARCH_SCRIPT`; its checker emits unconditionally and the
engine drops out-of-scope findings. An unknown scope value fails plugin
loading.

**`capabilities`** — a payload key listing coverage the plugin provides
(`"capabilities": ["raw-io"]` from scitex-io). The engine requires some for
a project type (`spi.REQUIRED_CAPABILITIES`, currently
`research -> raw-io (scitex-io>=0.5.0)`). When no installed plugin declares a
required capability, linting a file of that project raises
`LinterPluginError` — a research project never lints "clean" because the
plugin that owns provenance coverage is missing or too old.

The engine ships **no call->rule or axes-hint tables of its own**:
`STX-IO*`/`STX-PA*` mappings come from scitex-io, `STX-ST*` from
scitex-stats, `STX-P*`/`STX-FM*` (and the `axes_hints`) from figrecipe.

## Tests live with the rule

Rule tests live in the **owning package**, not in `scitex-dev`. The test imports the engine, applies the rule to a snippet, asserts the rule fired:

```python
# tests/test_linter_p006.py  (in figrecipe)
from scitex_dev.linter.checker import lint_source

def test_p006_flags_s_kwarg():
    issues = lint_source("ax.scatter(x, y, s=10)")
    assert any(i.rule.id == "STX-P006" for i in issues)
```

This is the structural argument for the per-package layout: rule + API + test all change in lockstep, so an API rename can't silently outrun the rule.

## Doc-block linting (`.md`, `.rst`)

`scitex-dev linter validate-files <file>` works on more than `.py`:

| Extension | Handler | Source-of-truth file |
|---|---|---|
| `.py` | `lint_source` | direct |
| `.ipynb` | `_ipynb.lint_ipynb` — extracts code cells from the JSON | per-cell virtual filepath `nb.ipynb::cell-N` |
| `.md` / `.markdown` | `_md.lint_md` — extracts ` ```python` fenced blocks | per-block virtual filepath `README.md::block-N` |
| `.rst` | `_rst.lint_rst` — extracts `.. code-block:: python` directives | per-block virtual filepath |

Structural rules (`STX-S001`–`S005`) are skipped automatically for snippet contexts (notebooks/READMEs/RST blocks aren't expected to have a `__main__` guard or module docstring). Issue line numbers are remapped back to the source file's actual line.

## Ecosystem-wide sweep

```bash
scitex-dev linter sweep                                   # human-readable
scitex-dev linter sweep --json                            # machine-readable
scitex-dev linter sweep --package figrecipe               # one package
scitex-dev linter sweep --strict                          # CI gate (exits non-zero on any issues)
```

The sweep walks every package registered in `scitex_dev._ecosystem._core.ECOSYSTEM` (skipping `archived` and `template` categories), lints `README.md` / `README.rst` / `docs/sphinx/index.rst` / `docs/sphinx/quickstart.rst` / `docs/index.{md,rst}` for each, and emits a per-package summary.

This is what catches READMEs that *teach* the wrong API — a class of bug nothing else surfaces.

Moving a rule to its owner, project-auditor plugins and the source-enforcement
provider are in [27_linter-rule-ownership.md](27_linter-rule-ownership.md).

## Related

- [`02_package/08_quality.md`](../02_package/08_quality.md) — quality-checklist that calls into `scitex-dev linter` as one of the release gates.
- [`05_development/02_periodic-audits.md`](../05_development/02_periodic-audits.md) — `scitex-dev ecosystem audit-*` is the **structural** auditor (project layout, CLI shape, skill conformance); `scitex-dev linter` is the **code-pattern** auditor (anti-patterns inside `.py`/`.ipynb`/`.md`/`.rst`). Run both periodically.
- [`02_package/07_github-actions.md`](../02_package/07_github-actions.md) — wiring `scitex-dev linter sweep --strict` into CI.
