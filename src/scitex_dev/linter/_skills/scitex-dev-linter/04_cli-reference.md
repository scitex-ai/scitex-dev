---
description: |
  [TOPIC] scitex-dev linter CLI Reference
  [DETAILS] Top-level subcommands of `scitex-dev linter` — validate-files, format-files, lint-and-run, list-rules, list-rules-all, mcp, completion helpers.
tags: [scitex-dev-linter-cli-reference]
---

# CLI Reference

`scitex-dev linter` is the entry point installed by `pip install scitex-dev`.

The standalone compatibility entry point renders the same `scitex-dev linter`
usage and examples. Subcommands appear once in example paths; mounting the
group under another CLI prefix retains that prefix.

## Top-level options

| Flag                | Purpose                                                |
|---------------------|--------------------------------------------------------|
| `-V / --version`    | Show version and exit                                  |
| `--help-recursive`  | Show help for the root and every subcommand            |
| `--json`            | Emit machine-readable JSON output where supported      |
| `-h / --help`       | Show help                                              |

## Lint / format

| Command         | Purpose                                                 |
|-----------------|---------------------------------------------------------|
| `validate-files`   | Check Python files for SciTeX pattern compliance        |
| `format-files`  | Auto-fix SciTeX pattern issues in Python files          |
| `lint-and-run`  | Lint then execute a Python script                       |

## Rules / introspection

| Command            | Purpose                                                |
|--------------------|--------------------------------------------------------|
| `list-rules`       | List all built-in SciTeX lint rules                    |
| `list-rules-all`   | List all rules, including plugin-supplied ones         |
| `list-python-apis` | List the public Python API surface                     |

## MCP / completion

| Command                    | Purpose                                          |
|----------------------------|--------------------------------------------------|
| `mcp`                      | MCP (Model Context Protocol) server management   |
| `completion`               | Shell tab-completion management                  |
| `show-completion-bash`     | Print the bash completion script                 |
| `show-completion-zsh`      | Print the zsh completion script                  |
| `show-completion-status`   | Show shell completion installation status        |

## Configuration precedence

```
1. Explicit CLI flags
2. ./pyproject.toml [tool.scitex-dev.linter]  (legacy [tool.scitex-linter] still read with a DeprecationWarning)
3. ./config.yaml (project-local)
4. $SCITEX_DEV_LINTER_CONFIG (path to a YAML file; legacy $SCITEX_LINTER_CONFIG still read)
5. ~/.scitex/dev/linter/config.yaml (user-wide)
6. Built-in defaults
```

## Examples

```bash
scitex-dev linter validate-files src/
scitex-dev linter list-rules --json
scitex-dev linter format-files path/to/file.py
scitex-dev linter mcp list-tools
```

`format-files` writes a change only when the result compiles, differs in nothing but
that change, and keeps every comment. It leaves a call with options alone
(`pd.read_csv(path, sep=";")`, `fig.savefig(path, dpi=600)`), and one that does not
show its file type. Each such place is printed as `Not fixed FILE:LINE: reason`, and
listed as `not_fixed` with `--json`.

See `10_cli-reference.md` for prior detailed reference.
