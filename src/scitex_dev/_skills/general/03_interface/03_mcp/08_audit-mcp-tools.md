---
description: |
  [TOPIC] Interface Mcp Audit
  [DETAILS] SciTeX MCP automated audit — `scitex-dev ecosystem audit-mcp-tools`. Coverage matrix, what it flags, custom dict format. Parallels `audit-cli`.
tags: [scitex-general-interface-mcp-audit-mcp-tools]
---

# §7. Automated check — `scitex-dev ecosystem audit-mcp-tools`

> **Status — shipped (2026-04-30).** Static + behavioral checks for §1–§6 implemented in `scitex_dev/_cli/audit/_summary/_mcp_audit.py`. Tests in `tests/scitex_dev/_cli/audit/_summary/test__mcp_*.py`. The §9 [10_audit-checklist.md](10_audit-checklist.md) remains the manual fallback for anything not yet automated.

- Opt-in linter that walks every `scitex-*` package's `_mcp_server.mcp` instance.
- Each rule has a severity (`_severity.py`): an error makes the command fail, a warning does not.
- Part of the base install; the former extra `cli-audit` is gone.

```bash
pip install scitex-dev
scitex-dev ecosystem audit-mcp-tools <package-name>
scitex-dev ecosystem audit-mcp-tools --all --json > mcp-drift.json
scitex-dev ecosystem audit-mcp-tools <pkg> --behavioral   # also probe `<cli> mcp ...`
scitex-dev ecosystem audit-mcp-tools <pkg> --write-parity-baseline   # record the §6 backlog (ratchet)
```

## Coverage matrix

| Rule                                                                  | Section | Status      | Notes                                                                |
|-----------------------------------------------------------------------|---------|-------------|----------------------------------------------------------------------|
| Single `FastMCP` instance at `scitex_<pkg>._mcp_server.mcp`           | §1      | ✅ static   | `_resolve_mcp_server` tries `_mcp_server`, `mcp_server`, `_mcp.server`, `mcp.server`, `_mcp`, `mcp`, `_server`, `_mcp._server`, and in each the names `mcp`, `server`, `app`. |
| Umbrella mounts with `safe_mount` (not hand-wrap, not direct `.mount`) | §1     | ✅ static   | Reads `scitex/_mcp/` of the installed umbrella as text. Two distinct violations: a tool of the package written by hand there although the package has a server, and a direct `mcp.mount(...)` outside `_compat.py`. |
| The same defect, seen from a package that does not ship the umbrella | §1u | ✅ static | `scitex/_mcp/` ships in the UMBRELLA. In the audit of any other package the finding is attributed to `scitex` and is a **warning**: that package cannot fix it and must not be gated on it. Warn-tier sibling of an error rule, same construction as `§10w` beside `§10`. |
| The umbrella finds the server of the package                          | §1u     | ✅ static   | A **warning** when the package has a server, but not under a module and name in `_MCP_PATH_CANDIDATES` / `_MCP_ATTR_CANDIDATES` of the umbrella: its tools are then missing from `scitex mcp start`. |
| An error about a server in `_server` or `_mcp._server`                | §1w–§6w | ✅ static   | A **warning**: the audit looks there only since 2026-12-25, so these packages passed because nobody looked. The text says what to do. |
| No double prefix (`<pkg>_<pkg>_*`)                                    | §1      | ✅ static   | Per-tool name check.                                                  |
| Standalone tools use bare names when umbrella mounts with namespace   | §1/§2   | TODO        | The umbrella adds the namespace `<pkg>` at mount time, so a tool registered on `scitex_<pkg>._mcp_server.mcp` must NOT start with `<pkg>_`. Not checked yet; it should flag pre-prefixed standalone tools (the scitex-dataset 2026-05-06 case — 21 `dataset_<x>` tools renamed at once). |
| Tool naming `<pkg>_<verb>_<noun>` snake_case                          | §2      | ✅ static   | snake_case + verb/noun split + bare-verb-allowlist for `_save`/`_speak`/etc. |
| Required subcommands (`mcp start | doctor | list-tools | install`) on the CLI | §3 | ✅ behavioral | Only with `--behavioral`: probes `<cli> mcp <sub> --help` for each of the four. Without that option `audit-cli` reads the command tree: `mcp list-tools` (§1a), `mcp install` (§14, a warning). TODO: `start` and `doctor`. |
| `mcp list-tools` accepts `-v|-vv|-vvv` and `--json`                   | §4      | ✅ behavioral | Monotonic ladder check + JSON parseability.                          |
| `<pkg>_skills_list` and `<pkg>_skills_get` present                    | §5      | ✅ static   | Accepts both prefixed and bare (Convention A vs B).                  |
| Every public Python API has matching MCP tool                         | §6      | ✅ static   | Functions only (classes filtered); >50% missing → flag. With a committed `.scitex/dev/mcp-parity-baseline.yaml` (`--write-parity-baseline`): exact shrink-only ratchet — new gap or stale entry → flag, backlog count printed. |
| Every MCP tool traces back to a public Python API (no orphans)        | §6      | ✅ static   | Skill-tool envelope (`skills_*`) excluded; >3 orphans → flag.        |
| No banned synonyms in tool names (`io_ls`, `io_rm`, …)                | §2      | ✅ static   | Maps `ls`→`list`, `rm`→`delete`, `display`→`show`, etc.              |
| JSON-schema arg parity at `-vvv`                                      | §6      | ❌ TODO     | Currently only verifies `--json` parses, not arg-name/type match.    |

The matrix layout mirrors `audit-cli` ([CLI §1d](../02_cli/07_audit-cli.md)).

## What it should flag

- **Mount drift.** The umbrella writes tools of a package by hand (`@mcp.tool()` around an import of that package) although the package has a server that it could mount.
- **Standalone-prefix drift.** Standalone `_mcp_server.mcp` registers a tool whose name starts with `<pkg>_` while the umbrella mounts it with the namespace `<pkg>` — strip the prefix in the standalone (the namespace is added at mount time).
- **Double prefix.** Tool names `<pkg>_<pkg>_*` after mount.
- **Banned bare leaves.** Tool name = `<pkg>` only (no verb), or `<pkg>_<verb>` only with no noun where transitive.
- **Synonyms.** `<pkg>_ls` instead of `<pkg>_list`; `<pkg>_rm` instead of `<pkg>_delete`. Same "Avoid" column as the CLI catalog.
- **Parity gap.** Public Python API exists but no MCP tool wraps it (or vice versa: orphan MCP tool with no matching API).
- **Missing skills tools.** `<pkg>_skills_list` / `<pkg>_skills_get` absent.
- **Missing `mcp` subcommands** on the CLI (`start`, `doctor`, `list-tools`, `install`).
- **`mcp list-tools` ladder broken.** `-vv` output ⊄ `-v` output (level not additive).

## Output and exit code

- **Output:** human-readable findings on stderr; machine-readable summary on stdout when `--json` passed.
- **Exit code:** `0` without an error-severity finding, `1` with one. For a single package that could not be audited `2`; with `--all` that is `1`.
- **Not checked:** when a part could not look, for example because the umbrella `scitex` or the package `fastmcp` is not installed, or because a module where the server is looked for does not load, the output says `not checked:` with the reason, and `--json` has it in `not_checked`. It does not change the exit code.

## Operational notes

- Run in CI for every `scitex-*` repo.
- The §6 parity check needs only the package. The two rows about the umbrella need an installed `scitex`.
- Skip pass-through entries (same exemption mechanism as the CLI auditor — see [CLI §1c](../02_cli/05_pass-through.md)).
