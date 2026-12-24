---
description: |
  [TOPIC] Interface Python Api Import Conventions
  [DETAILS] Standalone vs umbrella import conventions. `pip install scitex-io` → `import scitex_io as sio`. `pip install scitex` → `import scitex.io as sio`. Skills and READMEs document both forms. Inside package source, use the standalone form. User code (scripts, notebooks, research projects, and the usage examples skills teach) writes `import scitex as stx`.
tags: [scitex-general-interface-python-api-import-conventions]
---

# Import Conventions

Every SciTeX subpackage ships in two ways. **Both must be documented in every package's skill / README** because which one a user has installed is outside the skill's control.

## The two paths

| Install command                  | Required import                | Notes                                                                |
|----------------------------------|--------------------------------|----------------------------------------------------------------------|
| `pip install scitex-io`          | `import scitex_io as sio`      | Standalone top-level module; `scitex.` namespace not available       |
| `pip install scitex` (umbrella)  | `import scitex.io as sio`      | Umbrella re-exports each standalone via `_LazyModule` machinery      |
| `pip install scitex scitex-io`   | either works                   | Both imports resolve to the same module object                       |

Empirically verified 2026-04-23 in a fresh `python:3.11` container:

```text
pip install scitex-io   → import scitex_io as sio   ✓
                       → import scitex.io as sio    ✗  (ModuleNotFoundError: 'scitex')
```

## Rules for documentation

- **Skill / README examples MUST show both forms** side-by-side, with a one-line note on when each applies. Readers land on the skill without knowing which install path they took.
- **Inside the package's own source code**: use the standalone form (`from scitex_io import save`) — the package cannot assume the umbrella is installed alongside it.
- **In user-facing examples that assume the umbrella**: write `import scitex as stx`. This is the form user code uses (user decision 2026-11-19; the linter's STX-S005 expects it in scripts).

## Hard rule — no umbrella imports inside standalone source

**OK** in `src/scitex_xxx/`:    `from scitex_yyy import foo`
**NG** in `src/scitex_xxx/`:    `from scitex.yyy import foo` / `import scitex.yyy` / `import scitex`

The umbrella is a re-export shim. When standalone source imports
`scitex.yyy`, Python must first import `scitex`'s `__init__.py` —
which sets up the lazy re-export machinery for **every** subpackage in
the umbrella. On NFS-mounted home directories (HPC, shared workstations)
this turns a single `scitex-scholar` CLI invocation into hundreds of
small `stat()` calls across the whole umbrella tree. A standalone
package that imports its peer through `scitex_yyy` only pays for
`scitex_yyy`.

This applies recursively to peer standalones too:
`scitex-scholar` calling `scitex.dict.DotDict` should be
`scitex_dict.DotDict`. The umbrella version goes through one extra
indirection (`scitex.dict` → `scitex_dict`) but the cost is the
umbrella's `__init__.py` setup, not the indirection itself.

Audited by **PA-304** (`audit-python-apis`). Triggers as `error` on any
`from scitex.X` / `import scitex.X` / `import scitex` line inside
`src/<pkg>/**/*.py` of a standalone package (i.e. any package whose
`import_name` in the registry is not `scitex`).

**PS-238** (`scitex-dev ecosystem audit-project`) covers what PA-304 leaves out: a part of
the umbrella (`scitex.X`) imported inside a function, or named as text in
`try_import_optional("scitex.X")`. No test of the package notices when such an
import stops working. It is a warning since 2026-12-24 and becomes an error one
release later. An import that must stay takes an `audit.exemptions` entry with
its reason.

## Side-by-side example (copy into package skills)

```python
# If you installed the standalone:
#     pip install scitex-io
import scitex_io as sio
sio.save(df, "results.csv")

# If you installed the umbrella:
#     pip install scitex
import scitex.io as sio
sio.save(df, "results.csv")
```

Both forms call the same function; the difference is which module namespace Python resolves. Choose the install path that matches the project's dependency story — standalone if the package is a leaf dependency, umbrella if the project uses many SciTeX packages at once.

## Two scopes: user code vs package-internal code

Decided by the user on 2026-11-19:

| Code | Umbrella import | Enforced by |
|---|---|---|
| **User code**: scripts, notebooks, research projects, and the usage examples in skills and READMEs | `import scitex as stx` | STX-S005 (scripts) |
| **Package-internal code** (`src/<pkg>/`, and a package's dependencies) | never: import peer leaves directly | PA-304 and PS-238 (source), PS-139 (`pyproject` deps), SK-601 (package source shown in a skill, i.e. a ```python block headed by a `src/` path) |

Before this decision, SK-601 flagged any `import scitex as stx` anywhere in skill text. It now applies only
to package source shown in a skill.

## When to use which path

| Project shape                              | Recommended install     |
|--------------------------------------------|-------------------------|
| Leaf research project using only `scitex.io` | `pip install scitex-io` (standalone) |
| Research project using 5+ scitex modules    | `pip install scitex` (umbrella)      |
| Library packaged for distribution           | depend on standalones only (avoid umbrella as transitive dep) |
| Notebook tutorials / teaching material      | umbrella (one install, full surface) |

## See also

- [01_ecosystem/05_re-export.md](../../01_ecosystem/05_re-export.md) — the umbrella's re-export mechanism (`_LazyModule`)
- [04_lazy-imports-and-optional-deps.md](04_lazy-imports-and-optional-deps.md) — the per-standalone optional-dep pattern
