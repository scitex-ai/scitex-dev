---
description: |
  [TOPIC] Release preparation and publication
  [DETAILS] Source-owned Dev release contract: exact-head checks, the version in pyproject.toml, immutable tag validation, and tag-driven OIDC publication. Leaves own their release procedures.
tags: [scitex-dev-full-update]
---

# Release preparation and publication

Use the package being released as the source of truth. Dev dispatches checks;
its release workflow does not define publication for every leaf. Host rollout
is a separate step: [19_release-deploy.md](19_release-deploy.md).

## Current Dev workflow

Inspect `.github/workflows/pypi-publish-and-github-release-on-tag.yml` in the
source under review. Its current behavior is:

| Event | Behavior |
|---|---|
| Push a `vX.Y.Z` tag | Prove the tag, build, inspect and install the files, publish to PyPI through the `pypi` environment, then create the GitHub release |
| Dispatch on `main` with an existing `tag` | The same chain, for a tag that is not on PyPI yet |
| Dispatch on `main` with `ask` | Publish nothing; only ask whether PyPI accepts this workflow as the publisher |

The proof refuses a tag that is not a first-parent commit of `main`, differs
from the version in `pyproject.toml`, has no changelog section, or whose merged
pull request lacks one of the needed green checks. A skipped check is not green.

## Prepare the candidate

1. Confirm the user's release scope and inspect clean/dirty source, current
   tags and published versions. Preserve unrelated work; use an owned worktree.
2. Review changes since the last release and write accurate changelog entries.
   Dev's version stands in `pyproject.toml`; raise it there, together with its
   `## [X.Y.Z]` changelog heading. `__init__.py` reads the installed version.
3. Check README, docs and skills against source and actual command help. Keep
   static, behavioral, artifact and served-document evidence separate. Use the
   [documentation-drift skill](../general/05_development/22_documentation-drift.md).
4. Integrate accepted source and qualify the combined tree. Review every PR
   check at the exact head, including optional consent/security failures.
   Merge normally with the reviewed head guard; do not enable auto-merge or
   bypass a failed check.
5. Promote through the ordinary release PR to `main`. After all checks pass,
   choose an unused canonical version tag on the accepted main commit. Push
   only that tag, never a blanket `--tags` push: the push publishes. Published
   tags are immutable.

## Follow the publication

Inspect the entire outcome of the tag's run. If it stopped before PyPI for an
infrastructure reason, dispatch the same workflow from `main` with `tag` set to
that tag. Do not replace that path with manual uploads, a different publisher,
synthetic verdicts or relaxed checks.

The workflow owns GitHub release creation after PyPI succeeds. Verify the
published wheel/sdist identities, normal installation with the declared
extras, dependency consistency and documented interfaces separately. Do not
infer success from a tag or GitHub release page alone.

Preserve failed-run evidence. Diagnose source or infrastructure failures before
attempting the next normal qualification; this playbook does not request
forced reruns, tag replacement or automatic host updates.
