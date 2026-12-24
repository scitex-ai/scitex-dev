---
description: |
  [TOPIC] Lint rules — who owns and emits them
  [DETAILS] How a lint rule moves from the engine to the package that owns it (handover), which packages declare plugins today, the `scitex_dev.audit.project` entry point for repository checks, the logging-owned source enforcement, and how a provider declares that it replaces another one. Use when moving a rule id, when two plugins claim one id, or when writing a project-auditor plugin.
tags: [scitex-general-ecosystem-linter-plugins]
---

# Who owns and emits a lint rule

> How a package ships rules: [08_linter-plugins.md](08_linter-plugins.md).

## Moving an engine rule to its owner (handover)

Who owns what — and why the remaining engine rules stay — is the table in
`docs/rule-ownership.md` (scitex-dev). An engine rule moves with NO
behaviour change (scitex-dev >= 0.65.0):

1. List it in `scitex_dev.linter._rules._handover.HANDOVER` with its owning
   distribution (`spi.HANDOVER`). Only that distribution may then declare
   the id; anyone else still collides.
2. The owner declares the rule with identical metadata and ships a checker
   that emits it through `spi.add_issue(issues, rule, line, col, src,
   config)` — the engine's own emission gate (`requires`, `disable`,
   `# stx-allow`, per-rule pin, category floor) — so severities per project
   type cannot drift. `spi.is_script` is the engine's script verdict. Pin
   `scitex-dev>=0.65.0` (an older engine rejects the id as a collision).
3. With the owner installed the engine stops emitting the id; without it the
   engine copy still fires (compatibility shim).
4. Prove it: `scitex-dev linter fingerprint <corpus> --out before.json` on
   develop, then `... --against before.json` with the owner installed — it
   must print `identical` (rule metadata, every finding, corpus hashes).
5. Remove the engine copy once the owner release is on PyPI and pinned.

Moved so far:

| Rule(s) | Now owned by |
|---|---|
| `STX-S001/S003/S004/S006/S008`, `I006`, `P010`, `P005` | scitex-session |
| `STX-I001/I009`, plus the FM001–FM009 checker code (capability `fm-checker`) | figrecipe |
| `STX-I002` | scitex-stats |
| `STX-I003/S007` | scitex-io |
| `STX-I007` | scitex-logging |

`STX-I004/I005` are retired. Their ids stay reserved in
`_rules/_retired.py`, and a plugin that declares one fails to load.

An id can also move between two plugins (P005: figrecipe to session). The
owner's declaration supersedes the predecessor's instead of colliding.

A leaf that cannot pin `scitex-dev>=0.65.0` declares a moved id only when
`spi.HANDOVER` names it as the owner (feature detection).

## Migration status (2026-Q2)

- **Engine**: `scitex-dev` ships it. The legacy `scitex-linter` package is a thin alias that still works; the `scitex-linter` console script and `python -m scitex_linter` are kept for the soft-migration window.
- **Plugins**: `figrecipe` ships the `P0xx` (plot) and `FM0xx` + `FIG001` (figure) families — a growing set, so read it live with `scitex-dev linter list-rules-all --json` instead of trusting an id range quoted here. Other packages with `_linter_plugin.py` declared: `scitex_io`, `scitex_stats`, `scitex_audio`, `scitex_clew`, `scitex_notification`. `IO*`/`PA*` (including the raw-file-I/O family PA002 + IO016-IO019) are owned and emitted by scitex-io, `ST*` by scitex-stats; the engine keeps only cross-cutting `S*`, `I*`, `EH*`, `NM*`, `TQ*`, `NL*`, `NET*`, `HPC*`, `EX*`. Remaining engine-side emitter of a leaf rule: the `print()`-in-session check for figrecipe's `STX-P005`.
- **Console scripts**: `scitex-dev linter <subcommand>` is the canonical path. `scitex-linter <subcommand>` aliases it.

## Project-auditor plugins

Repository checks use the separate `scitex_dev.audit.project` entry-point
group. AST linter checkers keep their existing contract. A project provider
returns rule metadata plus checks accepting `(repo, violation_class, out)`:

```python
def get_plugin():
    return {
        "rules": [("PS-234", "§4b", "Runtime state stays host-local.",
                   "E", "runtime-state-gitignored")],
        "checks": [check_runtime_gitignore],
        "registry_checks": [check_runtime_registry_gitignore],
    }
```

```toml
[project.entry-points."scitex_dev.audit.project"]
scitex-dev = "scitex_dev._runtime_gitignore_plugin:get_plugin"
```

The engine registers these rules in the normal project catalog and invokes
their checks during `audit-project` and `audit-all`. Optional `registry_checks` accept
`(scitex_dir, violation_class, out)` and run through
`ecosystem audit-registry-layout` against its explicit registry root;
project checks do not scan the host registry automatically. Providers receive
the violation class from the engine; they must not import its registry, which
is still being assembled at discovery time. Broken providers, duplicate
rule IDs/checkers, and collisions with engine rules abort discovery rather
than silently omit checks. Reinstall after changing entry-point metadata.
PS-234 is owned by scitex-dev because it enforces the shared ecosystem
configuration/runtime contract; its implementation lives in the provider.

## Logging-owned source enforcement

`scitex-logging` supplies PS-220 metadata and the detector shared by its
`scitex_dev.audit.project` and `scitex_dev.linter.plugins` providers. Every
builtin print under `src` is an error, including JSON, caller-owned streams,
and nested `scripts`, `examples`, `docs`, or `tests`. Necessary logging backend
construction has an exact statement-level proof; the owning package has no
blanket output exemption. Use `getLogger()` for stderr diagnostics,
`getConsole()` for formatted stdout, and `getPlainConsole().emit()` for exact
stdout or explicitly supplied streams.

Both entry-point groups require the installed `scitex-logging` provider.
Missing, broken, malformed, or duplicated providers abort the audit instead
of reporting reduced coverage as success. Quiet settings affect verbosity;
they do not permit a missing checker or a checker exception. PS-220 cannot be
disabled, deferred, or downgraded by project configuration or comments.
Existing entry-point groups and consumer imports retain their names.

Linter providers retain their existing `(source_lines, config)` checker
constructor. A checker declaring `accepts_filepath = True` additionally gets
`filepath=...`. `scitex_dev.linter.spi.Issue` is the same value as the historical
`checker.Issue`; rule/checker imports no longer require a partially initialized
checker module during discovery.

Distinct owners can inspect one API pattern for different concerns: IO saving
and figure dimensions both apply to `savefig`. The existing `call_rules` view
retains the first provider in sorted entry-point order. The additive
`call_rule_groups` maps each pattern to every distinct declared Rule. The
engine runs eligible groups with existing category and availability gates,
and reports each owning rule once per source site. Repeated rule IDs,
contradictory mappings, providers, and identical checker objects fail visibly.
Factory-bound checker classes sharing a lexical name remain separate objects.

## Declared provider ownership transitions

A successor may add a `replaces` tuple to its existing four payload keys. Each
`scitex_dev.linter.spi.ProviderReplacement` names the predecessor's exact
distribution, entry-point name and value, and complete advertised rule IDs:

```python
ProviderReplacement(
    distribution="scitex-ui",
    entry_point="ui",
    value="scitex_ui._linter_plugin:get_plugin",
    rule_ids=tuple(f"STX-UI{number}" for number in range(101, 108)),
)
```

The loader validates every discovered provider before selecting the declared
successor, independent of discovery order. The predecessor's full rule corpus
must exactly match the declaration, and the successor must offer every one of
those IDs. Partial, unknown, ambiguous, repeated, competing, cyclic, or self
replacements fail; mandatory logging ownership cannot be displaced. Ordinary
ownership collisions still fail. The declaration is dormant when the named
distribution has no advertised linter provider, so the archived package need
not be installed. A named distribution advertising an unfamiliar entry point
fails instead of being silently ignored. Discovery uses the supplied entry
points and never consults unrelated installed metadata during injected tests.

The selected payload keeps the four historical result keys, adding structured
`provider_replacements` receipts. A cached discovery emits one levelled stderr
notice per active replacement. Quiet settings suppress notices while retaining
the receipts and every validation failure. This lets SDK UI and legacy UI
coexist during the declared seven-rule transition without removing either
package or changing consumer APIs.
