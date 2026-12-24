---
description: |
  [TOPIC] Interface Mcp Checklist
  [DETAILS] SciTeX MCP manual audit checklist — run before shipping a package's MCP server. Items marked (A) are checked by `scitex-dev ecosystem audit-mcp-tools`; (B) needs its option `--behavioral`; the rest are manual.
tags: [scitex-general-interface-mcp-audit-checklist]
---

# §9. Audit checklist

Run through this list before shipping a package's MCP server. Items marked **(A)** are covered by the auditor `scitex-dev ecosystem audit-mcp-tools` ([08_audit-mcp-tools.md](08_audit-mcp-tools.md)), items marked **(B)** by the same command with `--behavioral`; the rest are manual.

## Server registration

- [ ] **(A)** Single `FastMCP` instance at `scitex_<pkg>._mcp_server.mcp` (no parallel definitions).
- [ ] **(A)** The umbrella finds the server where it looks (§1u) and mounts it; it writes none of the package's tools by hand in `scitex/_mcp/`.
- [ ] One naming convention per package: bare names or already prefixed names, not a mix.
- [ ] **(A)** No double-prefix tool names (`<pkg>_<pkg>_*`).
- [ ] A tool whose dependency is missing returns a clear "install with `pip install scitex-<pkg>`" message — the leaf directly, or `pip install "scitex[all]"`; never a per-feature extra ([01_ecosystem/26](../../01_ecosystem/26_the-only-extra-is-all.md)).
- [ ] No imports of vendored copies (`from scitex._<pkg>._...`) in the umbrella — the server of the standalone is the only source.

## Tool naming

- [ ] **(A)** Every tool name is `<pkg>_<verb>_<noun>` snake_case.
- [ ] Hyphenated CLI names map to underscores in MCP (`list-formats` → `list_formats`).
- [ ] **(A)** No banned synonyms (`<pkg>_ls`, `<pkg>_rm`, `<pkg>_display`, ...) — match the catalog "Prefer" column from [CLI §1c](../02_cli/06_noun-verb-catalog.md).
- [ ] **(A)** No bare-noun (`<pkg>_<noun>`) or bare-verb (`<pkg>_<transitive_verb>`) tool names.

## Required CLI subcommands (§3)

- [ ] **(B)** `<cli> mcp start` exists and launches stdio MCP server.
- [ ] **(B)** `<cli> mcp doctor` exists, exits 0 when healthy.
- [ ] **(B)** `<cli> mcp list-tools` exists, accepts `-v|-vv|-vvv` and `--json`.
- [ ] **(B)** `<cli> mcp install` exists, shows the setup and can merge it into a JSON client config. (`show-installation` is its retired name.)

## `mcp list-tools` ladder (§4)

- [ ] **(B)** Default output: tool names only.
- [ ] **(B)** `-v` adds signatures; output ⊃ default.
- [ ] **(B)** `-vv` adds one-line docstrings; output ⊃ `-v`.
- [ ] **(B)** `-vvv` adds full docstring + source path + JSON-schema; output ⊃ `-vv`.
- [ ] **(B)** `--json` produces a JSON array; each element has at least `name`.

## Skills integration (§5)

- [ ] **(A)** `<pkg>_skills_list` exists and delegates to `scitex_dev.ecosystem.list_skills(package=…)`.
- [ ] **(A)** `<pkg>_skills_get` exists and delegates to `scitex_dev.ecosystem.get_skill(package=…, name=…)`.
- [ ] Both return the canonical JSON shape (`{"skills": [...]}` and `{"name", "content", "frontmatter"}`).

## Python-API parity (§6)

- [ ] **(A)** Every public Python API in `scitex_<pkg>` has a matching MCP tool.
- [ ] **(A)** Every MCP tool in `<pkg>` traces back to a public Python API (no orphans).
- [ ] Argument names and types match between Python and MCP signatures.
- [ ] JSON output shape matches between `<cli> --json` and the MCP tool result (top-level keys identical, value types match).
- [ ] Parity documented in the package's `SKILL.md`.

## Process & install hygiene (lessons from §8)

- [ ] After editing `_mcp_server.py`, **server process** is restarted (not just `/mcp reconnect`).
- [ ] No orphan `site-packages/<pkg>/` directory shadowing the editable install (`python -c "import <pkg>; import inspect; print(inspect.getsourcefile(<pkg>))"` → editable repo path).
- [ ] No stale `__editable__.<pkg>-*.pth` files for old versions.
- [ ] No vendored copies under `scitex._<pkg>._...` that duplicate `scitex_<pkg>...`.

## Cross-references

- [ ] CLI side has matching `mcp` subcommand entries in [CLI §1e](../02_cli/03_required-introspection-commands.md).
- [ ] Python-API side documents `<cli> mcp list-tools` as the introspection counterpart of `list-python-apis` (in [03_interface/01_python-api/SKILL.md](SKILL.md)).
