---
description: |
  [TOPIC] Self Penetration Test — independent attack before a security-sensitive change ships
  [DETAILS] Before a change that handles credentials, authentication, network boundaries, user isolation, payment or any secret goes to its owner or ships, a second, independent agent attacks it with real processes and the change's own fixtures. It tries to break every claimed guarantee and removes defences one at a time to see whether a test fails. Findings go to a private file; the author fixes each with a test that fails without the fix; the attack repeats until clean. Use before requesting review of, or shipping, any security-sensitive change.
tags: [scitex-general-quality-self-penetration-test]
---

# Self Penetration Test

A security change is not ready because its author's tests pass. The author
wrote the tests from the same mental model as the code, so they share its
blind spots. Before the change goes to its owner for review, or ships, an
**independent agent attacks it**. First use: the attack broke three guarantees
that the author's tests claimed to cover.

## When it applies

Credentials, authentication, network boundaries, user isolation, payment,
anything that handles secrets. If unsure whether a change qualifies, run it.

## The attack

1. **Independent.** A different agent from the author, with a fresh context.
   Give it the code and the *claimed guarantees* (for example "user A can
   never read user B's data"). Never give it the author's conclusions,
   test results or "what I checked".
2. **Real, not read-through.** Start real processes, use the change's own
   fixtures, send real requests. Reading the diff and judging it fine is not
   an attack.
3. **Break each guarantee.** Try to violate every claimed guarantee,
   including through neighbouring paths the author did not list.
4. **Remove defences one at a time.** Disable one defence, run the tests.
   If they stay green, that defence has no real test (the control is inert,
   see [04_verification-controls.md](04_verification-controls.md) §7).
   Restore it before the next removal.

## Handling findings

- Write findings to a **private file**, never a public issue. PR text stays
  neutral: no exploit detail, no reproduction steps.
- The author fixes **every** finding with a test that **fails without the
  fix**. Confirm that by reverting the fix once.
- Repeat the attack on the fixed change. Only a clean round makes it ready.
- Report honestly what was **not tested** (platforms, scale, external
  services, timing). A clean round covers only what it attempted.

## Checklist

- [ ] Attacker independent, given code and guarantees only
- [ ] Real processes and fixtures used
- [ ] Every guarantee attacked; every defence removed once
- [ ] Findings in a private file; PR text neutral
- [ ] Each finding fixed with a test that fails without it
- [ ] Final round clean; untested areas listed in the hand-off
