---
description: |
  [TOPIC] License And Cla
  [DETAILS] Ecosystem-wide policy for licensing (SPDX `AGPL-3.0-only`) and the Contributor License Agreement gate. Covers the AGPL-only rationale, the organization-level CLA check (ruleset + required workflow in scitex-ai/.github, ledger GitHub App), signing, and the ledger shape.
tags: [scitex-general-ecosystem-license-and-cla]
---

# License and CLA (ecosystem policy)

## License: `AGPL-3.0-only`

### Why AGPL v3.0
SciTeX ships under AGPL v3.0 to enforce the [Four Freedoms](https://www.gnu.org/philosophy/free-sw.en.html) across networked deployments — closing the SaaS loophole left open by GPL.

### Why `-only`, not `-or-later`
- `-or-later` lets users redistribute under any future AGPL version (v4, v5…) — losing maintainer control over license drift.
- `-only` pins to v3.0 explicitly. Re-licensing requires a deliberate decision and contributor agreement.

### Required `pyproject.toml`

```toml
[project]
license = "AGPL-3.0-only"
```

- This is the [PEP 639](https://peps.python.org/pep-0639/) SPDX expression. Any other value triggers `REL-11_invalid_pep639_license`.
- Do **NOT** add a `License :: …` trove classifier — PEP 639 deprecated those alongside SPDX adoption. setuptools ≥80 rejects builds containing one (`E5C13_orphan_license_classifier`).

### Required `LICENSE` file
Standard AGPL-3.0 text at repo root.

## CLA (Contributor License Agreement)

All commits to scitex-ai repositories must come from **signed contributors** or
**allowlisted accounts** (`bot*`, `ywatanabe1989`, `LLEmacs`). External
contributors sign once, by PR comment.

### One organization-level configuration

The CLA check is configured once, in `scitex-ai/.github`. Repositories carry
no CLA workflow of their own.

| Piece | Where |
|---|---|
| Enforcement | Organization ruleset **"CLA required"**: required workflow on PRs into each repository's default branch, `main` and `develop` (`.github` itself excluded; org admins may bypass) |
| Required workflow | `scitex-ai/.github/.github/workflows/cla-required.yml`, pinned by commit in the ruleset |
| Check logic | `scitex-ai/.github/.github/workflows/cla.yml` (reusable; pinned by `cla-required.yml`) |
| Ledger | `scitex-ai/.github`, branch `cla`, `signatures/cla.json` (one org-wide ledger) |
| Ledger write credential | GitHub App `scitex-cla-ledger` (App ID `6165505`, write access to `scitex-ai/.github` only); key in the organization secret `CLA_LEDGER_APP_PRIVATE_KEY` |
| Agreement text | `CLA.md` at each repository's root (linked on its default branch) |

To change the allowlist, App or ledger, edit `cla-required.yml` (or `cla.yml`)
in `scitex-ai/.github`, merge, then point the ruleset at the new commit.

Files required in every repository: `CLA.md` and `CONTRIBUTING.md` (which
references the CLA). Do **not** add `.github/workflows/cla.yml`: it would run a
second, duplicate CLA check, and a personal-access-token caller is retired.

### Signing

The bot comments on an unsigned PR with the phrase to post. A ruleset workflow
is not started by `issue_comment`, so the signature is recorded on the next
run of the check: a push to the PR, or a re-run of the failed check. Each run
reads every PR comment.

### Ledger shape

`signatures/cla.json` must be a JSON **object** with a `signedContributors`
array, never a bare `[]`; the action crashes on a bare array with
`Cannot read properties of undefined (reading 'some')`.

## Rule codes

### Existing (in `scitex_dev._pyproject_lint`)
- `REL-11_invalid_pep639_license` — pyproject `license` is not the SPDX expression `"AGPL-3.0-only"`.
- `E5C13_orphan_license_classifier` — `License :: …` trove classifier present (rejected by setuptools ≥80).

### Future (TODO, 0.9.x)
- `E5C14_malformed_cla_signatures` — the org ledger `signatures/cla.json` (scitex-ai/.github, branch `cla`) is not a JSON object with key `signedContributors`.
