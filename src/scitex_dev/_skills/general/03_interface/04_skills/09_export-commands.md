---
description: |
  [TOPIC] Skills Export Commands
  [DETAILS] The `scitex-dev dev skills` CLI — `list`, `get`, `install`, `expand-tags` — for managing the source-of-truth-to-installed-copy pipeline: where `install` puts skills, its options, how to check the result, and the rule that installed copies must never be edited directly (a pre-tool-use hook blocks such edits).
tags: [scitex-general-interface-skills-export-commands]
---

# Export Commands

```bash
scitex-dev dev skills list                     # List skills across installed packages
scitex-dev dev skills get <pkg> <name>         # Print one skill
scitex-dev dev skills install                  # Install the skills of every package
scitex-dev dev skills expand-tags <tag>        # Paths of the skill files with this tag
```

`install` was once two commands, `export` and `collect`. Both still work as
hidden, deprecated names, and so does the group without `dev`
(`scitex-dev skills …`), which prints a notice. Do not use them in new text.

## Where `install` puts the skills

| Call | Destination |
|---|---|
| `install` | `~/.scitex/skills/<pkg>/public/`, with links in `~/.agents/skills/` and `~/.claude/skills/` ([06_public-vs-private.md](06_public-vs-private.md)) |
| `install --directory <DEST>` | One flat folder, for CI scripts and exports. It must be outside a Git checkout |

```bash
scitex-dev dev skills install --directory /tmp/audit-skills --package scitex-writer
```

## Options of `install`

| Option | Purpose |
|---|---|
| `--package <name>` | Install only one package |
| `--directory <dir>` (or `--dest`) | Flat target folder instead of the default layout |
| `--source installed` / `--source pypi` | Take the skills from the installed packages, or from PyPI |
| `--link` / `--no-link` | Symlink to an editable source (the default for editable installs) / always copy |
| `--no-harness-links` | Skip the links in `~/.agents/skills/` and `~/.claude/skills/` |
| `--clean` | Refresh the requested packages completely |
| `--dry-run`, `--json` | Print what would happen; as JSON |

## Source of Truth

The package source is the single source of truth — `src/<pkg>/_skills/<pip-name>/` contains real files that are bundled in wheels. Installed copies are generated and must **never** be edited directly (a pre-tool-use hook blocks such edits).

## Verification

```bash
scitex-dev dev skills install --package <pkg> --dry-run
scitex-dev dev skills list --package <pkg>
```

Editable installs (`pip install -e .`) are installed as **symlinks** to the source tree — edits appear instantly. Wheel installs give **copies** — edits need a new release and a new install. See [08_editable-installation.md](08_editable-installation.md).

## Cross-references

- [10_how-to-update.md](10_how-to-update.md) — full edit-and-install workflow
- [11_troubleshooting.md](11_troubleshooting.md) — when an install fails or finds nothing
