---
description: |
  [TOPIC] Ecosystem Quality Checklist — automation and reporting
  [DETAILS] §8-§10 of the periodic quality checklist: test workflows run every night, optional dependencies stay small, and the two outputs of each pass (a table of anomalies for the human, an append-only log for trends). Use at the end of a checklist pass, or when a nightly schedule is missing.
tags: [scitex-general-quality-checklist]
---

# Quality Checklist §8–§10 — automation and reporting

> §0–§7: [02_checklist.md](02_checklist.md).

## 8. Nightly workflows are scheduled

Every package test workflow should run daily (07:00 UTC) and support
`workflow_dispatch`:

```yaml
on:
  push: {branches: [develop, main]}
  schedule:
    - cron: "0 7 * * *"
  workflow_dispatch:
```

## 9. Optional-deps hygiene

- Leaf pkgs keep a minimal default install; heavy deps go in
  `[project.optional-dependencies]`.
- Every package defines an `[all]` extra (may be empty for utilities).
- Consumers of scitex pkgs pin min version in their pyproject (see
  `01_ecosystem/02_dependency-and-version-pinning.md`).

## 10. Reporting back

Two outputs per pass.

### 10a. Current-state table (for the human)

`| package | branch | push | CI | notes |` — anomalies only. Verify
each finding (no false positives). Mark pre-existing test-debt as such.

### 10b. Append-only audit log (for regression tracking)

Append one entry per pass to `scitex-dev/quality-audits/YYYY-MM-DD.md`
(top-level, not `logs/` which is gitignored):

```markdown
## YYYY-MM-DD HH:MM UTC — /speak-and-call pass

- Fixes applied:
  - <pkg>: <one-line fix> (<commit-sha>)
- Outstanding (flagged for user):
  - <pkg>: <one-line blocker>
- Next scheduled check: <ScheduleWakeup delay / cron>
```

Makes multi-week trends legible ("audio fails same way 3/7" → systemic).
