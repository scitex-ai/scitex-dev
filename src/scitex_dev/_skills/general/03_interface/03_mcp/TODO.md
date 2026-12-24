---
description: |
  [TOPIC] Todo
  [DETAILS] SciTeX MCP Convention — Open TODOs — see file body for details.
tags: [scitex-general-interface-mcp-TODO]
---

# SciTeX MCP Convention — Open TODOs

User-tracked items for the canonical MCP skill. Strike through (`~~item~~`) when done.

## Package sweeps — closed by scitex 2.30.2

The table of 26 files in `scitex/_mcp_tools/` that had to be converted to
`safe_mount` is gone, because the files are: the umbrella mounts every package
of the registry in one loop (`scitex/_mcp/__init__.py`). Still written by hand
there:

- [ ] `scitex/_mcp/_notification_tools.py` — five tools around
      `scitex_notification`. Move them to the server of that package.

## `audit-mcp-tools` linter — shipped (2026-04-30)

- [x] **`scitex-dev ecosystem audit-mcp-tools`** is live.

  Source: `scitex_dev/_cli/audit/_summary/_mcp_audit.py`. Tests:
  `tests/scitex_dev/_cli/audit/_summary/test__mcp_*.py`.
  Reuses every helper from `audit-cli`: registry cascade, severity tiers,
  `_filter_violations`, `_watchdog`, `_isolated_streams`, JSON/human emitters.
  Same flag surface: `--all`, `--json`, `--dry-run`, `--registry`, `--rule §X`,
  `--exclude §X`, `--severity`, `--timeout`, `--behavioral`.

  Iterates the registry; for each package imports the server from the modules
  in [08_audit-mcp-tools.md](08_audit-mcp-tools.md) and walks its tools.
  Packages without a server are skipped with
  `no FastMCP instance in supported module exports`.

  ### Coverage now

  | Rule | Status         | Notes                                                                  |
  |------|----------------|------------------------------------------------------------------------|
  | §1   | ✅ static      | Hand-wrap and direct-mount detection in the umbrella, server not found by the umbrella (§1u), double prefix. |
  | §2   | ✅ static      | snake_case, banned synonyms (`ls`/`rm`/…), needs-noun verbs.           |
  | §3   | ✅ behavioral  | `mcp start | doctor | list-tools | install` probed via `--help`. |
  | §4   | ✅ behavioral  | `-v|-vv|-vvv` monotonic check + `--json` parseability.                 |
  | §5   | ✅ static      | `<pkg>_skills_list` + `<pkg>_skills_get` (Convention A and B).         |
  | §6   | ✅ static      | Python-function-API ↔ MCP-tool parity (with prefix normalisation, classes filtered out). |

  ### Resolved design questions

  1. **Rule numbering** — kept §1–§9 from this skill, reused as-is.
  2. **Convention A vs B** — handled. Skills check accepts both prefixed
     and bare forms; parity strips `<short>_` before comparison.
  3. **Single source of truth** — defaults to per-package introspection;
     umbrella-mounted alternative deferred until cross-validation needed.
  4. **`--behavioral`** — implemented; same opt-in flag and per-subprocess
     timeout cap as `audit-cli`.

  ### Still open

  - [ ] §6 parity threshold is coarse (>50% missing → flag). A future
        `--strict` mode could flag every individual gap.
  - [ ] §3 has no static check: without `--behavioral` a package without
        `mcp start`, `mcp doctor` or `mcp install` passes.
  - [ ] A standalone tool that already starts with `<pkg>_` is not flagged.
  - [ ] No JSON-schema arg-spec parity check for `-vvv` content yet — we
        only verify the JSON parses, not that arg names/types match the
        Python signature.

## Documentation

- [x] Split monolithic `03_interface/03_mcp.md` into per-section files (this directory).
- [x] Remove the legacy `03_interface/03_mcp.md` flat file. Parent `general/SKILL.md` now points at `03_interface/03_mcp/SKILL.md`.

## Reference example

- [ ] Auto-generate a reference shape file showing the canonical `_mcp_server.py` structure (parallel to CLI's [16_example.md](../02_cli/16_example.md)). Source: `~/proj/scitex-audio/src/scitex_audio/_mcp_server.py`.

## Design questions

- [ ] Should `mcp doctor` exit 1 on degradation or always 0? Current spec says "0 healthy / 1 degraded / 2 critical" — consistent with `audit-cli` severity tiers.
- [ ] Should the umbrella `scitex` itself expose `dev_audit-mcp-tools`, or only via `scitex-dev`?
- [ ] Cleanup of vendored `scitex._dev._rename`, `scitex._dev._mcp` modules — they're now unused after the dev.py mount refactor. Delete in a follow-up PR after confirming no callers remain.
