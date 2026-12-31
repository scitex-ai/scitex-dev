#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""``core.hooksPath`` wiring, shared by every real-git-hook leaf.

A script at ``<repo>/.githooks/<name>`` is INERT until git is told to
look there — by default git only reads ``.git/hooks/``. So installing
the symlink is half an installation, and the half that is missing has no
symptom: the hook is present, readable, executable, and never runs.

This module exists because there are now TWO leaves that need the second
half (``enable-pre-push`` and ``enable-pre-commit``), and the wiring has
one rule that must not drift between them:

    ADDITIVE, THEN REFUSE.
    unset            -> set to .githooks
    already .githooks -> no-op
    anything else    -> REFUSE unless forced

An operator who pointed ``core.hooksPath`` somewhere of their own has
made a decision, and silently clobbering it is how a helpful installer
disables somebody's tooling. The prior value is always printed when
``--force`` takes effect.

"Unset" is not "no hooks": git then runs what lies in ``.git/hooks``, and
stops doing so the moment the key is set. :func:`stop_if_hooks_go_silent`
applies the same rule to those.
"""

from __future__ import annotations

import filecmp
import os
import subprocess
from pathlib import Path

import click

#: The directory every scitex-dev git hook deploys into.
HOOKS_DIR = ".githooks"

#: The names git looks for on this side of a push. Other files in the
#: folder (``*.sample``, helpers) are never run by git.
HOOK_NAMES = (
    "applypatch-msg",
    "commit-msg",
    "fsmonitor-watchman",
    "post-applypatch",
    "post-checkout",
    "post-commit",
    "post-index-change",
    "post-merge",
    "post-rewrite",
    "pre-applypatch",
    "pre-auto-gc",
    "pre-commit",
    "pre-merge-commit",
    "pre-push",
    "pre-rebase",
    "prepare-commit-msg",
    "reference-transaction",
    "sendemail-validate",
)

#: ``core.hooksPath`` is already ours; nothing to do.
WIRED = "wired"

#: It was unset and is now ours.
CONFIGURED = "configured"

#: It pointed elsewhere and ``force`` was given.
FORCED = "forced"

#: It points elsewhere and ``force`` was not given.
REFUSED = "refused"

#: ``git`` itself could not be run.
NO_GIT = "no-git"

#: ``git config`` ran and failed.
FAILED = "failed"


def read_hookspath(project: Path | str) -> str | None:
    """Current ``core.hooksPath`` for ``project``.

    ``""`` means git answered and the key is unset; ``None`` means git
    could not be run at all. Collapsing those two would report "unset"
    for a machine with no git and then try to configure it.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(project), "config", "--get", "core.hooksPath"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    return proc.stdout.strip()


def _runs(hook: Path) -> bool:
    """Git skips a hook that is not executable."""
    return hook.is_file() and os.access(hook, os.X_OK)


def hooks_going_silent(project: Path | str) -> list[Path]:
    """Hooks git runs today and would no longer run from ``.githooks``.

    One with an identical copy in ``.githooks`` goes on running and is not
    listed. Empty when git cannot be run: nothing can be wired then either.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--git-path", "hooks"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return []
    if proc.returncode != 0:
        return []
    current = Path(project) / os.path.expanduser(proc.stdout.strip())
    ours = Path(project) / HOOKS_DIR
    if current.resolve() == ours.resolve():
        return []
    silent = []
    for name in HOOK_NAMES:
        hook, copy = current / name, ours / name
        if not _runs(hook):
            continue
        if _runs(copy) and filecmp.cmp(hook, copy, shallow=False):
            continue
        silent.append(hook)
    return silent


def stop_if_hooks_go_silent(
    project: Path | str, *, force: bool = False, dry_run: bool = False
) -> None:
    """Refuse, before anything is changed, to switch off hooks in use.

    Exits 1 without ``force``. With ``force`` the hooks are named and the
    caller goes on. A dry run only says which of the two would happen.
    """
    silent = hooks_going_silent(project)
    if not silent:
        return
    names = ", ".join(str(hook) for hook in silent)
    if force:
        verb = "would switch off" if dry_run else "switched off"
        click.echo(click.style(verb, fg="yellow") + f"  {names} (--force given)")
        return
    verb = "would refuse" if dry_run else "refused"
    click.echo(
        click.style(
            f"{verb}    git runs these hooks today and would stop running them: "
            f"{names}\n"
            f"    Move what they do into {HOOKS_DIR}/, or pass --force to switch "
            "them off. Nothing was changed.",
            fg="red",
        ),
        err=True,
    )
    if not dry_run:
        raise SystemExit(1)


def plan_hookspath(current: str | None, *, force: bool) -> str:
    """What :func:`wire_hookspath` WOULD do, given ``current``. Pure.

    Split out so ``--dry-run`` and the real run cannot disagree: the
    dry-run reports this function's answer, and the real run acts on it.
    """
    if current is None:
        return NO_GIT
    if current == HOOKS_DIR:
        return WIRED
    if not current:
        return CONFIGURED
    return FORCED if force else REFUSED


def wire_hookspath(project: Path | str, *, force: bool = False) -> tuple[str, str, str]:
    """``(status, previous value, detail)``. Writes only when it must.

    ``status`` is one of :data:`WIRED`, :data:`CONFIGURED`,
    :data:`FORCED`, :data:`REFUSED`, :data:`NO_GIT`, :data:`FAILED`.
    """
    current = read_hookspath(project)
    planned = plan_hookspath(current, force=force)
    if planned in (NO_GIT, WIRED, REFUSED):
        return planned, current or "", ""
    proc = subprocess.run(
        ["git", "-C", str(project), "config", "core.hooksPath", HOOKS_DIR],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return FAILED, current or "", (proc.stderr or proc.stdout).strip()
    return planned, current or "", ""


__all__ = [
    "CONFIGURED",
    "FAILED",
    "FORCED",
    "HOOKS_DIR",
    "HOOK_NAMES",
    "NO_GIT",
    "REFUSED",
    "WIRED",
    "hooks_going_silent",
    "plan_hookspath",
    "read_hookspath",
    "stop_if_hooks_go_silent",
    "wire_hookspath",
]

# EOF
