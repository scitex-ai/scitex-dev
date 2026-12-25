#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ecosystem git-flavoured commands: `clone`, `checkout`, `pull`,
`install`, `sync-remote`.

Note: this module previously ALSO defined an `ecosystem sync` command,
but `_cmds/_sync.py` registers a command of the same name and is wired
AFTER this module in `_registry.py::register_ecosystem_commands` — so
`_sync.py`'s version always won (Click's `Group.add_command` is a
plain dict assignment; later registration wins) and the one here was
unreachable dead code. Removed during the 2026-07-10 CLI-standardization
audit pass rather than left to bit-rot.
"""

import click

from ...._ecosystem.help_spec import CliHelp, Example, SpecCommand


def register(ecosystem):
    def _git_progress(idx, total, name, status, msg):
        mark = {"ok": "✓", "err": "✗", "skip": "·", "dry": "·"}.get(status, "?")
        click.echo(f"[{idx}/{total}] {mark} {name}: {msg}", err=True)

    @ecosystem.command(
        "clone",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Clone every ecosystem repo into DEST (default ~/proj/).",
            description=(
                "Default is dry-run — pass --yes to actually clone. Note: "
                "`clone` is intentionally separate from `bulk` — it "
                "creates package dirs that don't exist yet, while "
                "`bulk` can only iterate already-registered local "
                "packages.",
            ),
            examples=(
                Example("{prog} ecosystem clone", "Preview (dry-run)."),
                Example("{prog} ecosystem clone --yes", "Apply."),
                Example(
                    "{prog} ecosystem clone --dest /scratch/proj --yes",
                    "Clone into a custom directory.",
                ),
                Example(
                    "{prog} ecosystem clone --https --branch main --yes",
                    "HTTPS remotes, main branch.",
                ),
                Example("{prog} ecosystem clone -p scitex-io --yes", "One package."),
            ),
        ),
    )
    @click.option("--dest", default="~/proj", show_default=True, help="Parent dir.")
    @click.option("--branch", default="develop", show_default=True)
    @click.option("--https", is_flag=True, help="Use https:// URLs (default ssh).")
    @click.option("--package", "-p", multiple=True, help="Specific packages.")
    @click.option("--jobs", "-j", default=4, show_default=True, type=int)
    @click.option(
        "--dry-run",
        is_flag=True,
        default=True,
        help="(default) Print what would run; do nothing. Pass --yes to apply.",
    )
    @click.option("--json", "as_json", is_flag=True)
    @click.option(
        "--yes", "-y", is_flag=True, help="Apply for real (overrides default dry-run)."
    )
    def ecosystem_clone(dest, branch, https, package, jobs, dry_run, as_json, yes):
        from pathlib import Path as _Path

        from ...._ecosystem._git_ops import clone_all

        # Dry-run is default; --yes overrides to apply for real.
        effective_dry_run = dry_run and not yes
        results = clone_all(
            dest=_Path(dest),
            branch=branch,
            use_ssh=not https,
            packages=list(package) or None,
            jobs=jobs,
            dry_run=effective_dry_run,
            on_progress=None if as_json else _git_progress,
        )
        if as_json:
            import json as _json

            click.echo(
                _json.dumps(
                    {k: {"exit": v[0], "msg": v[1]} for k, v in results.items()},
                    indent=2,
                )
            )
        rc = 0 if all(v[0] == 0 for v in results.values()) else 1
        raise SystemExit(rc)

    @ecosystem.command(
        "checkout",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="git checkout <branch> in every ecosystem clone.",
            description=(
                "Default is dry-run — pass --yes to actually checkout. "
                "Equivalent to `bulk -- git -C ~/proj/{} checkout "
                "BRANCH` — see `ecosystem bulk --help`.",
            ),
            examples=(
                Example("{prog} ecosystem checkout develop", "Preview."),
                Example("{prog} ecosystem checkout develop --yes", "Apply."),
                Example(
                    "{prog} ecosystem checkout main -p scitex-io --yes",
                    "One package.",
                ),
            ),
        ),
    )
    @click.argument("branch")
    @click.option("--package", "-p", multiple=True, help="Specific packages.")
    @click.option(
        "--dry-run",
        is_flag=True,
        default=True,
        help="(default) Print what would run; do nothing. Pass --yes to apply.",
    )
    @click.option(
        "--yes", "-y", is_flag=True, help="Apply for real (overrides default dry-run)."
    )
    @click.option("--json", "as_json", is_flag=True)
    def ecosystem_checkout(branch, package, dry_run, yes, as_json):
        from ...._ecosystem._core import ECOSYSTEM as _ECO
        from ...._ecosystem._git_ops import checkout_all

        if dry_run and not yes:
            for n, info in _ECO.items():
                if info.get("archived") or (package and n not in package):
                    continue
                click.echo(f"would run in {info['local_path']}: git checkout {branch}")
            raise SystemExit(0)
        results = checkout_all(
            branch=branch,
            packages=list(package) or None,
            on_progress=None if as_json else _git_progress,
        )
        if as_json:
            import json as _json

            click.echo(
                _json.dumps(
                    {k: {"exit": v[0], "msg": v[1]} for k, v in results.items()},
                    indent=2,
                )
            )
        rc = 0 if all(v[0] == 0 for v in results.values()) else 1
        raise SystemExit(rc)

    @ecosystem.command(
        "pull",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="git pull --rebase in every ecosystem clone (parallel).",
            description=(
                "Default is dry-run — pass --yes to actually pull. "
                "Equivalent to `bulk -- git -C ~/proj/{} pull --rebase` "
                "— see `ecosystem bulk --help`.",
            ),
            examples=(
                Example("{prog} ecosystem pull", "Preview."),
                Example("{prog} ecosystem pull --yes", "Apply."),
                Example("{prog} ecosystem pull --yes -j 8", "Apply, 8 parallel workers."),
                Example("{prog} ecosystem pull -p scitex-io --yes", "One package."),
            ),
        ),
    )
    @click.option(
        "--no-rebase", is_flag=True, help="Use plain git pull (default --rebase)."
    )
    @click.option("--package", "-p", multiple=True, help="Specific packages.")
    @click.option("--jobs", "-j", default=4, show_default=True, type=int)
    @click.option(
        "--dry-run",
        is_flag=True,
        default=True,
        help="(default) Print what would run; do nothing. Pass --yes to apply.",
    )
    @click.option(
        "--yes", "-y", is_flag=True, help="Apply for real (overrides default dry-run)."
    )
    @click.option("--json", "as_json", is_flag=True)
    def ecosystem_pull(no_rebase, package, jobs, dry_run, yes, as_json):
        from ...._ecosystem._git_ops import pull_all

        if dry_run and not yes:
            from ...._ecosystem._core import ECOSYSTEM as _ECO

            for n, info in _ECO.items():
                if info.get("archived") or (package and n not in package):
                    continue
                cmd = "git pull" + ("" if no_rebase else " --rebase")
                click.echo(f"would run in {info['local_path']}: {cmd}")
            raise SystemExit(0)
        results = pull_all(
            rebase=not no_rebase,
            packages=list(package) or None,
            jobs=jobs,
            on_progress=None if as_json else _git_progress,
        )
        if as_json:
            import json as _json

            click.echo(
                _json.dumps(
                    {k: {"exit": v[0], "msg": v[1]} for k, v in results.items()},
                    indent=2,
                )
            )
        rc = 0 if all(v[0] == 0 for v in results.values()) else 1
        raise SystemExit(rc)

    @ecosystem.command(
        "install",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="pip install every ecosystem package.",
            description=(
                "Default is dry-run — pass --yes to actually install. "
                "Equivalent to `bulk -- pip install -e ~/proj/{}` — see "
                "`ecosystem bulk --help`. The dedicated `install` "
                "command is kept for the per-package venv plumbing and "
                "shell-completion wiring that `bulk` does not perform.",
            ),
            examples=(
                Example("{prog} ecosystem install", "Preview (dry-run, per-package)."),
                Example(
                    "{prog} ecosystem install --extras all,dev --yes -j 4",
                    "CI-parity install: per-pkg .venv each.",
                ),
                Example(
                    "{prog} ecosystem install --venv current --yes",
                    "Legacy: install everything into the running venv.",
                ),
                Example("{prog} ecosystem install --source pypi --yes", "Install from PyPI."),
                Example(
                    "{prog} ecosystem install -p scitex-io --extras dev --yes",
                    "One package.",
                ),
            ),
        ),
    )
    @click.option(
        "--source",
        type=click.Choice(["editable", "pypi"]),
        default="editable",
        show_default=True,
        help="editable: pip install -e <local>; pypi: pip install <name> from PyPI.",
    )
    @click.option("--extras", default="", help="Comma-separated extras (e.g. dev,mcp).")
    @click.option(
        "--venv",
        type=click.Choice(["per-package", "current"]),
        default="per-package",
        show_default=True,
        help=(
            "per-package (DEFAULT): create ~/proj/<pkg>/.venv/ if missing "
            "and install INTO that venv — yields the canonical CI-parity "
            "layout where each package's [dev]/[all] extras are exercised "
            "in isolation. If ~/proj/<pkg>/.venv is a symlink (typically "
            "to ~/.venv from a shared-dev setup), it is REPLACED with a "
            "real venv so the deps don't bleed into the global one. "
            "current (opt-in): install into the running Python (shared "
            "dev venv) — use only when you intentionally want every peer "
            "installed into the same env."
        ),
    )
    @click.option("--package", "-p", multiple=True, help="Specific packages.")
    @click.option("--jobs", "-j", default=1, show_default=True, type=int)
    @click.option(
        "--dry-run",
        is_flag=True,
        default=True,
        help="(default) Print what would run; do nothing. Pass --yes to apply.",
    )
    @click.option("--json", "as_json", is_flag=True)
    @click.option(
        "--yes", "-y", is_flag=True, help="Apply for real (overrides default dry-run)."
    )
    @click.option(
        "--with-completions/--no-completions",
        default=False,
        show_default=True,
        help=(
            "Opt-in: after pip install, run `<binary> install-shell-completion "
            "--yes` for every package whose console script lands on PATH. "
            "Each writes a drop-in under the shell's per-user completion "
            "directory (bash: ~/.local/share/bash-completion/completions/); "
            "no rc file is edited (scitex-dev#1127)."
        ),
    )
    @click.option(
        "--completion-shell",
        type=click.Choice(["bash", "zsh", "fish"]),
        default="bash",
        show_default=True,
        help="Shell to wire completions for (used with --with-completions).",
    )
    @click.option(
        "-U",
        "--upgrade",
        is_flag=True,
        help=(
            "Pass --upgrade. OFF by default: on a shared venv this "
            "re-resolves DEPENDENCIES too, so a refresh can move "
            "numpy/torch under a package nobody was editing. The periodic "
            "refresh timer turns it on; an interactive run should not."
        ),
    )
    @click.option(
        "--no-deps",
        is_flag=True,
        help=(
            "Pass --no-deps. The RE-ASSERT pass for a shared venv: install "
            "each checkout as editable without letting the resolver touch "
            "anything else. Run it AFTER an --upgrade pass — that pass can "
            "replace a sibling's editable install with a PyPI wheel when a "
            "later package depends on it, and reports success while doing so "
            "(measured: ok=22 fail=0 with three packages left on wheels)."
        ),
    )
    def ecosystem_install(
        source,
        extras,
        venv,
        package,
        jobs,
        dry_run,
        as_json,
        yes,
        with_completions,
        completion_shell,
        upgrade,
        no_deps,
    ):
        from ...._ecosystem._git_ops import install_all, install_completions_all

        # Dry-run is default; --yes overrides to apply for real.
        effective_dry_run = dry_run and not yes
        results = install_all(
            source=source,
            extras=extras,
            venv=venv,
            packages=list(package) or None,
            jobs=jobs,
            dry_run=effective_dry_run,
            upgrade=upgrade,
            no_deps=no_deps,
            on_progress=None if as_json else _git_progress,
        )

        completion_results: dict | None = None
        if with_completions:
            # Only attempt for packages that pip-installed successfully —
            # a binary on PATH for a package whose pip install just failed
            # is at best stale, at worst missing.
            ok_pkgs = [name for name, (rc, _) in results.items() if rc == 0]
            if ok_pkgs:
                if not as_json:
                    click.echo(
                        f"\nWiring shell completions ({completion_shell}) for "
                        f"{len(ok_pkgs)} package(s)…",
                        err=True,
                    )
                completion_results = install_completions_all(
                    shell=completion_shell,
                    packages=ok_pkgs,
                    jobs=jobs,
                    dry_run=effective_dry_run,
                    on_progress=None if as_json else _git_progress,
                )

        if as_json:
            import json as _json

            payload = {k: {"exit": v[0], "msg": v[1]} for k, v in results.items()}
            if completion_results is not None:
                payload = {
                    "install": payload,
                    "completions": {
                        k: {"exit": v[0], "msg": v[1]}
                        for k, v in completion_results.items()
                    },
                }
            click.echo(_json.dumps(payload, indent=2))

        rc = 0 if all(v[0] == 0 for v in results.values()) else 1
        if completion_results is not None and any(
            v[0] != 0 for v in completion_results.values()
        ):
            rc = max(rc, 1)
        raise SystemExit(rc)

    @ecosystem.command(
        "sync-remote",
        hidden=True,
        epilog="Legacy. Prefer `ecosystem bulk` — see `ecosystem bulk --help`.",
    )
    @click.option(
        "--host",
        "-h",
        "hosts",
        multiple=True,
        help="Host name(s). Omit or pass 'all' to sync every enabled host.",
    )
    @click.option("--package", "-p", multiple=True, help="Specific packages.")
    @click.option("--dry-run", is_flag=True, help="Preview without syncing.")
    @click.option(
        "--unsafe",
        is_flag=True,
        help="Disable the ahead-check; allow clobbering unpushed remote commits.",
    )
    @click.option(
        "--no-install", is_flag=True, help="Skip pip install -e . after git pull."
    )
    @click.option("--no-stash", is_flag=True, help="Do not set uncommitted edits aside.")
    @click.option("--json", "as_json", is_flag=True, help="Output as structured JSON.")
    def ecosystem_sync_remote(
        hosts, package, dry_run, unsafe, no_install, no_stash, as_json
    ):
        """(deprecated) Sync ecosystem packages to remote hosts over SSH.

        Replaced by ``ecosystem packages`` (default observation mode,
        ``--dry-run`` preview, ``--apply`` to execute). This alias will
        be removed in the next major release.

        Each package on each host is: ahead-check -> set uncommitted
        edits aside -> git pull -> put those edits back -> pip install
        -e . . Packages whose remote working copy has unpushed commits
        are skipped by default (safety). Exits 1 when a package failed.

        Examples:

        \b
            scitex-dev ecosystem sync-remote --dry-run
            scitex-dev ecosystem sync-remote -h mba -h spartan
            scitex-dev ecosystem sync-remote -h all -p scitex-db
        """
        click.echo(
            "warning: `ecosystem sync-remote` is deprecated; "
            "use `ecosystem packages` (default observation, --dry-run preview, "
            "--apply to execute).",
            err=True,
        )
        from ..._utils import wrap_as_cli
        from ...._sync import failed_packages, sync_all

        host_list = list(hosts) if hosts else None
        if host_list == ["all"]:
            host_list = None
        pkgs = list(package) if package else None
        results: dict = {}

        def _sync(**kwargs):
            results.update(sync_all(**kwargs))
            return results

        try:
            wrap_as_cli(
                _sync,
                as_json=as_json,
                hosts=host_list,
                packages=pkgs,
                stash=not no_stash,
                install=not no_install,
                safe=not unsafe,
                confirm=not dry_run,
            )
        except SystemExit as done:
            failed = failed_packages(results)
            if failed:
                click.echo(f"error: not synced: {', '.join(failed)}", err=True)
            raise SystemExit(done.code or (1 if failed else 0)) from None
