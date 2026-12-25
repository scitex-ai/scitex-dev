#!/usr/bin/env python3
# Timestamp: 2026-02-26
# File: scitex_dev/sync_remote.py

"""Reverse sync operations: remote -> local.

Complements sync.py (local -> remote) with:
  - remote_diff(): Show uncommitted changes on remote hosts
  - remote_commit(): Commit + push dirty changes on remote hosts
  - pull_local(): Pull origin -> local repos

Safety model (same as sync.py):
  - All mutating operations default to confirm=False (preview only).
  - Pass confirm=True to actually execute.
"""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any

from .._core.config import DevConfig, HostConfig, get_enabled_hosts, load_config
from ._local import _build_ssh_args, _get_host_packages
from ._own_stash import find_entry, new_tag, put_back

# ---------------------------------------------------------------------------
# SSH helper (filters X11 noise)
# ---------------------------------------------------------------------------


def _run_ssh(host: HostConfig, remote_cmd: str, timeout: int = 120) -> dict[str, Any]:
    """Run a single SSH command and return structured result."""
    ssh_args = _build_ssh_args(host)
    ssh_args.append(remote_cmd)
    try:
        result = subprocess.run(
            ssh_args, capture_output=True, text=True, timeout=timeout
        )
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        stderr_lines = [
            line for line in stderr.splitlines() if "X11 forwarding" not in line
        ]
        stderr = "\n".join(stderr_lines).strip()
        if result.returncode == 0:
            return {"status": "ok", "output": stdout, "stderr": stderr}
        return {
            "status": "error",
            "output": stdout,
            "error": stderr or f"exit code {result.returncode}",
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": f"SSH command timed out ({timeout}s)"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def remote_diff(
    host: str | None = None,
    packages: list[str] | None = None,
    config: DevConfig | None = None,
) -> dict[str, Any]:
    """Show git diff on remote host(s). Read-only operation.

    Parameters
    ----------
    host : str | None
        Host name. None = first enabled host.
    packages : list[str] | None
        Package names. None = host-configured defaults.
    config : DevConfig | None
        Configuration.

    Returns
    -------
    dict
        {host_name: {package: {status, files, diff_stat, diff}}}.
    """
    if config is None:
        config = load_config()

    enabled = get_enabled_hosts(config)
    if host:
        enabled = [h for h in enabled if h.name == host]
    if not enabled:
        return {"error": f"Host '{host}' not found or not enabled"}

    results: dict[str, Any] = {}
    for h in enabled:
        host_pkgs = _get_host_packages(h, config)
        if packages:
            host_pkgs = [(n, d) for n, d in host_pkgs if n in packages]

        pkg_results: dict[str, Any] = {}
        for name, dir_name in host_pkgs:
            base = f"{h.remote_base}/{dir_name}"
            cmd = (
                f"cd {base} && "
                f"echo '---STATUS---' && git status --short && "
                f"echo '---STAT---' && git diff --stat && "
                f"echo '---DIFF---' && git diff"
            )
            r = _run_ssh(h, cmd)
            if r["status"] == "ok":
                output = r["output"]
                parts = output.split("---DIFF---")
                header = parts[0] if parts else ""
                diff = parts[1].strip() if len(parts) > 1 else ""

                stat_parts = header.split("---STAT---")
                status_text = (
                    stat_parts[0].replace("---STATUS---", "").strip()
                    if stat_parts
                    else ""
                )
                stat_text = stat_parts[1].strip() if len(stat_parts) > 1 else ""

                pkg_results[name] = {
                    "status": "dirty" if status_text else "clean",
                    "files": status_text,
                    "diff_stat": stat_text,
                    "diff": diff,
                }
            else:
                pkg_results[name] = r
        results[h.name] = pkg_results
    return results


def remote_commit(
    host: str,
    packages: list[str] | None = None,
    message: str | None = None,
    push: bool = True,
    confirm: bool = False,
    config: DevConfig | None = None,
) -> dict[str, Any]:
    """Commit dirty changes on a remote host and optionally push to origin.

    Safety: defaults to preview only. Pass confirm=True to execute.

    Parameters
    ----------
    host : str
        Host name (required).
    packages : list[str] | None
        Package names. None = host-configured defaults.
    message : str | None
        Commit message. Auto-generated if not provided.
    push : bool
        Push to origin after commit (default True).
    confirm : bool
        If False (default), preview only (dry run).
    config : DevConfig | None
        Configuration.

    Returns
    -------
    dict
        {package: {status, commands|output}}.
    """
    if config is None:
        config = load_config()

    enabled = get_enabled_hosts(config)
    target = next((h for h in enabled if h.name == host), None)
    if target is None:
        return {"error": f"Host '{host}' not found or not enabled"}

    host_pkgs = _get_host_packages(target, config)
    if packages:
        host_pkgs = [(n, d) for n, d in host_pkgs if n in packages]

    results: dict[str, Any] = {}
    for name, dir_name in host_pkgs:
        base = f"{target.remote_base}/{dir_name}"

        if not confirm:
            cmd = f"cd {base} && git status --short"
            r = _run_ssh(target, cmd)
            if r["status"] != "ok":
                results[name] = r  # not reached is not "nothing to commit"
                continue
            dirty_files = r.get("output", "").strip()
            if not dirty_files:
                results[name] = {"status": "clean", "message": "nothing to commit"}
                continue

            msg = message or f"chore({name}): sync from {host}"
            commit_cmds = [
                f"cd {base}",
                "git add -A",
                f"git commit -m {shlex.quote(msg)}",
            ]
            if push:
                commit_cmds.append("git push origin $(git rev-parse --abbrev-ref HEAD)")
            results[name] = {
                "status": "dry_run",
                "dirty_files": dirty_files,
                "commands": commit_cmds,
            }
            continue

        # Execute: check if dirty first
        status_r = _run_ssh(target, f"cd {base} && git status --short")
        if status_r["status"] != "ok":
            results[name] = status_r
            continue
        dirty = status_r.get("output", "").strip()
        if not dirty:
            results[name] = {"status": "clean", "message": "nothing to commit"}
            continue

        msg = message or f"chore({name}): sync from {host}"
        cmds = [f"cd {base}", "git add -A", f"git commit -m {shlex.quote(msg)}"]
        if push:
            cmds.append("git push origin $(git rev-parse --abbrev-ref HEAD)")
        results[name] = _run_ssh(target, " && ".join(cmds))

    return results


def _pull_one(path: Path, *, stash: bool) -> dict[str, Any]:
    """Pull one checkout; edits set aside for it come back whatever happens."""
    own = ""
    if stash:
        tag = new_tag()
        try:
            made = subprocess.run(
                ["git", "-C", str(path), "stash", "push", "-m", tag],
                capture_output=True,
                text=True,
                timeout=30,
            )
            problem = "" if made.returncode == 0 else made.stderr.strip() or "failed"
        except subprocess.TimeoutExpired as exc:
            problem = str(exc)
        own = find_entry(path, tag)
        if problem:
            error = f"git stash: {problem}"
            kept = put_back(path, own) if own else ""
            return {
                "status": "error",
                "error": f"{error}; {kept}" if kept else error,
                "stashed": bool(own),
            }

    try:
        result = subprocess.run(
            ["git", "-C", str(path), "pull", "origin"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = result.stdout.strip()
        error_lines = [
            line
            for line in result.stderr.strip().splitlines()
            if "X11 forwarding" not in line
        ]
        messages = "\n".join(error_lines).strip()
        pull_error = "" if result.returncode == 0 else messages
        if result.returncode != 0 and not pull_error:
            pull_error = f"exit code {result.returncode}"
    except (OSError, subprocess.SubprocessError) as exc:
        output, messages, pull_error = "", "", str(exc)

    kept = put_back(path, own) if own else ""
    if pull_error:
        where = kept or (
            "the uncommitted edits are back in the checkout" if own else ""
        )
        return {
            "status": "error",
            "error": f"{pull_error}\n{where}" if where else pull_error,
            "stashed": bool(own),
        }
    if kept:
        return {
            "status": "stash_conflict",
            "output": output or messages,
            "stashed": True,
            "error": kept,
        }
    return {"status": "ok", "output": output or messages, "stashed": bool(own)}


def pull_local(
    packages: list[str] | None = None,
    confirm: bool = False,
    stash: bool = True,
    config: DevConfig | None = None,
) -> dict[str, Any]:
    """Pull latest from origin to local repos.

    Safety: defaults to preview only. Pass confirm=True to execute.

    Parameters
    ----------
    packages : list[str] | None
        Package names. None = all configured packages.
    confirm : bool
        If False (default), preview only.
    stash : bool
        If True (default), set uncommitted edits to tracked files aside for
        the pull and put exactly those back. Other stash entries are not touched.
        If False and repo is dirty, pull proceeds as-is (may fail).
    config : DevConfig | None
        Configuration.

    Returns
    -------
    dict
        {package: {status, output|commands, stashed}}. ``stashed`` is True only
        when there were edits to set aside. After a conflict the status is
        ``stash_conflict`` and ``error`` names the stash entry with the edits.
    """
    if config is None:
        config = load_config()

    targets = config.packages
    if packages:
        targets = [p for p in targets if p.name in packages]

    results: dict[str, Any] = {}
    for pkg in targets:
        if not pkg.local_path:
            continue

        path = Path(pkg.local_path).expanduser()
        if not path.exists():
            results[pkg.name] = {"status": "skipped", "error": f"{path} not found"}
            continue

        # Check if repo is dirty
        status_result = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        changes = status_result.stdout.splitlines()
        is_dirty = bool(changes)
        has_edits = any(not line.startswith("??") for line in changes)

        if not confirm:
            entry: dict[str, Any] = {
                "status": "dry_run",
                "commands": ["git", "-C", str(path), "pull", "origin"],
            }
            if is_dirty:
                entry["dirty"] = True
                if stash and has_edits:
                    entry["note"] = "repo is dirty; would stash before pull"
            results[pkg.name] = entry
            continue

        try:
            results[pkg.name] = _pull_one(path, stash=stash)
        except Exception as e:
            results[pkg.name] = {"status": "error", "error": str(e)}
    return results


# EOF
