---
description: |
  [TOPIC] Five-interface audit
  [DETAILS] Audit Python, CLI, MCP, Web API and skills against requested source, installed metadata and actual execution coverage.
tags: [scitex-dev-interface-audit]
---

# Five-interface audit

Use this workflow when checking agent usability or documentation drift across
packages. Python owns business logic; CLI, MCP and Web adapters delegate to it.
Leaves own capability contracts, rules and skills. scitex-dev dispatches them;
scitex-sdk owns the Web API contract and host integration primitives.

## Discover without executing operations

```bash
scitex-dev --help-recursive
scitex-dev list-python-apis --json
scitex-dev mcp list-tools --json
scitex-dev docs get
scitex-dev docs search "interfaces" --json
scitex-dev dev skills list --package scitex-dev --json
scitex-dev dev skills get scitex-dev SKILL
scitex-dev dev skills install --package scitex-dev --claude-symlink --dry-run --json
```

Use each leaf's actual `--help` for its Python/MCP catalog commands. Leaf CLI
paths and catalog JSON envelopes are not yet identical. The central
`dev skills list --package <distribution> --json` route discovers registered
installed skills even when a leaf has no `dev skills` subgroup. Installation
writes `~/.scitex/skills/<pkg>/public/` and links each skill into the
harness skill directories (`general/03_interface/04_skills/06_public-vs-private.md`). A dry run does not install or prove client discovery.

## Inspect the requested checkout

From its root, substitute its distribution name for `scitex-dev`:

```bash
scitex-dev ecosystem audit-python-apis scitex-dev --path . --json
scitex-dev ecosystem audit-cli scitex-dev --path . --json
scitex-dev ecosystem audit-mcp-tools scitex-dev --path . --json
scitex-dev ecosystem audit-skills scitex-dev --path . --json
scitex-dev ecosystem audit-project scitex-dev --path . --json
```

Record the checkout commit, imported/installed versions and rule-provider
metadata separately. Python source auditing must inspect the resolved checkout,
not substitute a different installed copy. Missing source is not auditable.

An unresolved declaration target yields no declared skips; it does not establish
that the package is clean. Unexpected resolver failures propagate before child
audits start. Explicit paths still load their declarations, and malformed skip
configs still refuse. Owning source: `_cli/ecosystem/_cmds/_audit_masking.py::resolve_skip_rules`;
controls: `tests/scitex_dev/_cli/ecosystem/_cmds/test__audit_masking_resolution_followup.py`.

The ecosystem commands `audit-all`, `audit-cli`, `audit-mcp-tools`,
`audit-project`, `audit-django`, `audit-local-state` and `audit-registry-layout`
accept both `--severity warn` and `--severity warning` for the same warning
floor. Parsing maps either spelling to each auditor's existing internal value;
defaults, findings, filters and exit policies are unchanged. Other severity
vocabularies, such as hook actions, are separate contracts. Source-backed
parser and real project-audit parity controls live in
`tests/scitex_dev/_cli/test__severity.py`.

That spelling parity does not establish a shared reporting floor. The
`audit-all --severity` option currently reaches only `audit-cli`; the MCP,
skills, Python-API, project and Django auditors retain their own defaults.
For example, `audit-all --severity info` does not request info-level project
findings. To select the project auditor's own floor, invoke it explicitly:

```bash
scitex-dev ecosystem audit-project scitex-dev --path . --severity info --json
```

`_cli/ecosystem/_cmds/_audit_all.py::_run_audit` owns this dispatch behavior;
the aggregate uses its existing child exits, finding classification and declared
skip-rule policy. The reporting option does not turn an auditor's failure into
success. A uniform wrapper-wide floor remains an implementation gap; do not
treat alias acceptance or a zero unmasked-error tally as evidence that it works.

An absent MCP server, empty tool list or placeholder handler is missing coverage
or implementation, even if a discovery command exits zero. A symbol count does
not prove that those symbols are intended public capabilities or callable.

For Web APIs, read the SDK-owned `scitex-app/24_web-api-contract.md` skill from
an SDK installation that actually contains it. Its `scitex_dev.audit.project`
provider contributes `PS-SDK-WEB`, and its `scitex_dev.hooks` provider contributes
Web contract checks. Check entry-point metadata: newer checkout code does not
prove an older wheel supplies the provider. The targeted command is:

```bash
scitex-dev ecosystem audit-project scitex-dev --path . --rule PS-SDK-WEB --json
```

Use the leaf under review, not this example target, for its declarations.
Require the rule to be registered in the loaded project-rule registry. An
unavailable requested rule must return not-auditable; older dispatchers may
merely filter findings and return empty success, which is not proof of coverage.
The check parses inert descriptors and owned handler bindings; passing it does
not mount routes, enable hooks or verify live authorization/availability.

## Report evidence and gaps

For each interface record source implementation, installed discovery, host
admission/enablement and live execution separately, including untested states.
Five interfaces are the default target; document an explicit reason where one
is inapplicable. An unimplemented interface is not an exception by default.

Validate documented imports and signatures against the same source revision.
The public `verify_docs_and_skills(package_path, documents=[...])` helper can
statically check selected Markdown Python fences without exports or source
execution. Inspect `checked_scope`, `unverified`, `issues` and `limitations`;
dynamic/re-exported names, signatures, runtime results and other interfaces
require separate checks. `incomplete` must not be reported as a complete pass.
Check help/JSON discovery without invoking destructive operations. Use owned
fixtures for meaningful execution tests; never infer success from `--help`, a
catalog or a static audit alone. Report audited files/providers and skipped
coverage instead of calling a partial check an ecosystem-wide pass.
