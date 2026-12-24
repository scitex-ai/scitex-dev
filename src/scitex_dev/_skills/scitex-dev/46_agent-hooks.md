---
description: |
  [TOPIC] Agent hooks
  [DETAILS] Install the hook checks of a package, and the rule `dev.package-rules-before-write`: in a research project it runs the lint rules of the installed SciTeX packages before a Python file is written and refuses errors that the write would add.
tags: [scitex-dev-agent-hooks]
---

# Agent hooks

A package declares its rules as `HookRule` under the entry point group
`scitex_dev.hooks`. `scitex-dev dev hooks list-rules` lists those of scitex-dev.
Two kinds exist:

- a rule with a `check` is run by the hook command
  `python -m scitex_dev.hooks.dispatch --provider <package>`;
- a rule with only `implemented_in` is enforced by the script it names. The hook
  command and `dev hooks install` leave it out.

## Refuse new errors of the package rules before a write

Rule `dev.package-rules-before-write`. It holds no rule of its own: the rules,
their severity and their exceptions are those of `scitex-dev linter`, with the
plugins of the installed packages (scitex-io, figrecipe, scitex-session, ...).

### Switch it on

1. In the project, `.scitex/dev/config.yaml`. It is off without this key, and it
   acts only in research projects:

   ```yaml
   project-type: research
   hooks:
     package-rules-before-write: true
   ```

2. In the client, once per agent. `--python` names the environment that has the
   SciTeX packages of the project; rules of a package missing there do not run.

   ```bash
   scitex-dev dev hooks install --provider scitex-dev --harness claude \
       --config <settings.json> --python <env>/bin/python --dry-run
   ```

### What it does

- It looks at `.py` files written with `Write`, `Edit` and `MultiEdit` of Claude
  and `write_file` and `patch` of Hermes. The nearest `.scitex/dev/config.yaml`
  above the file decides.
- It lints the present text and the text after the change, and counts the
  findings of severity `error` per rule. It refuses when a rule has more of them
  than before, and names those on new or changed lines. So a file with old errors
  can be repaired step by step, and a line that has an error can be edited.
- It adds a check and hides nothing: `scitex-dev linter validate-files` still
  reports every error of the file, old or new (`--new-only` stays forbidden).
- An edit that does not apply (old text missing or not unique) is left to the
  tool, which reports it.

### Keep a deliberate exception

The same marks as for the linter; the refusal names the one that fits.

```python
handle = open(path)  # stx-allow: STX-PA002
```

For a finding about the whole file, in the header of the file:
`# stx-allow-file: STX-S001 (reason: ...)`. Rules about tests and `PS-220`
accept no exception.

### When the check cannot run

A broken plugin, a text that is not valid Python, an unreadable project config
or more than 5 seconds: the write passes, and one line with `DID NOT RUN` and
the cause goes to stderr. Rules skipped because a package is missing are named
in one line too. Claude hides the stderr of a passing hook, so the hook command
also prints the line as JSON (`additionalContext` for the model, `systemMessage`
for the user). Hermes has no such field: there it is only in the debug log.

For Hermes this also happens when the call does not tell the result: a `patch`
with `mode: patch`, a relative path, or an `old_string` that is not in the file
exactly (Hermes also accepts similar text).

Keep `scitex-dev linter validate-files` in the tests or in CI: it looks at the
whole file and at files written in another way, for example by a shell command.

Source: `hooks/_package_rules.py`, `hooks/_dispatch.py`,
`hooks/_install_provider.py`.
