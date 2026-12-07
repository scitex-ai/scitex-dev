---
description: |
  [TOPIC] Package icons: each leaf ships its own icon; scitex-dev is the registry.
  [DETAILS] The _assets/icon.svg + icon.toml convention, scitex_dev.icons, `ecosystem icons`, STX-IC001/IC002.
tags: [scitex-dev-package-icons]
---

# Package icons

Each package owns its icon. Consumers (figrecipe icon packs, writer and
live-paper, hub pages) read it from the owner through `scitex_dev.icons`,
never from a copy.

## Convention (in the leaf package)

```
src/<import_name>/_assets/icon.svg        # required, vector only
src/<import_name>/_assets/icon-mono.svg   # optional
src/<import_name>/_assets/icon.toml       # metadata
```

Ship both files as package data (setuptools `package-data`, or hatch's
default package inclusion).

```toml
[icon]
file = "icon.svg"
licence = "CC-BY-4.0"
attribution = "Font Awesome Free 6.7.2 by Fonticons, Inc. (https://fontawesome.com), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
source = "font-awesome-free"     # scitex | font-awesome-free | third-party-stock | third-party-brand
source_version = "6.7.2"
name = "file-pen"
style = "solid"
# provisional = true             # awaiting a final choice (warning)
# licence_confirmed = true       # required for third-party-stock / -brand
```

The metadata sits beside the icon, not in `pyproject.toml`, because a wheel
does not ship `pyproject.toml`; installed consumers could not read it.

## Use

```python
from scitex_dev import icons
rec = icons.get("scitex-clew")    # also "scitex_clew", "clew", or a checkout path
rec.path, rec.sha256, rec.licence, rec.attribution, rec.version
icons.list_icons(); icons.validate("scitex-clew"); icons.catalog()
```

```bash
scitex-dev ecosystem icons list [--json] [--check]
scitex-dev ecosystem icons validate [PKG ...] [--path CHECKOUT] [--json]
scitex-dev ecosystem icons show PKG [--svg [--mono]] [--json]
scitex-dev ecosystem icons audit-readmes [PATH ...] [--json]
```

Discovery uses `importlib.util.find_spec` on the top-level name: it finds
the package directory without running its `__init__`, so a consumer that
must not import a package can still read its icon.

## Validation codes

| Code | Meaning |
|---|---|
| ICON-000 | package not installed or ships no icon |
| ICON-001 | file missing, not XML, or root is not `<svg>` |
| ICON-002 | raster content (`<image>`, raster `data:` URI, `<foreignObject>`) |
| ICON-003 | active content (`<script>`, `on*` handlers) |
| ICON-004 | no licence declared |
| ICON-005 | unknown `source` |
| ICON-006 | Font Awesome icon without CC-BY-4.0, attribution, or version |
| ICON-007 | Font Awesome "brands" style (third-party trademarks) |
| ICON-008 | provisional (warning only) |
| ICON-009 | the declared mono variant fails 001-003 |
| ICON-010 | third-party stock or brand art without `licence_confirmed = true` |

## Lint rules

- **STX-IC001** (error): an `.svg` whose bytes match another package's
  registered icon. The owner's own project is exempt.
- **STX-IC002** (info, report-only): a README/markdown image of the retired
  rectangular "SciTeX for researchers" logo. The ecosystem uses the round
  icon; READMEs are migrated in a separate batch.

## figrecipe hook (for figrecipe to implement)

`fr.use_scitex_icons()` should register one icon pack resolved from the
registry, with the pack version derived from the icon hashes so a recipe
pins the exact files:

```python
def use_scitex_icons() -> str:
    import hashlib
    from scitex_dev import icons

    records = {r.package: r for r in icons.list_icons()}
    digest = hashlib.sha256(
        "".join(f"{p}:{r.sha256};" for p, r in sorted(records.items())).encode()
    ).hexdigest()[:12]
    pack = f"scitex@{digest}"
    register_icon_pack(pack, lambda name: icons.get(name).path,
                       url="https://scitex.ai")   # then: "scitex@<digest>:clew"
    return pack
```

Call it once per process (`register_icon_pack` rejects a second, different
resolver for the same id). Licences differ per icon, so per-asset credit
comes from `icons.get(name).licence` / `.attribution`, not from one
pack-level licence.

## Bundles and build-time copies

A consumer that cannot depend on the owner at run time (live-paper must not
import clew) reads the icon from the artefact that carries it, such as a
Clew bundle, or copies it at build time into a generated, git-ignored path.
A committed copy is what STX-IC001 rejects.
