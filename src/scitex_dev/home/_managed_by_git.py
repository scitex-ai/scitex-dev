#!/usr/bin/env python3
"""Keep ``~/.scitex`` managed by git so specs stay provable.

Problem
-------
Lifecycle gates (e.g. the agent spec-authority check) need a provable source
for every spec: a git repo, a clean HEAD, a digest. But ``sac agents create``
and its siblings scaffold spec directories straight into ``~/.scitex``,
which has historically been a plain directory — so every created spec is
authority-less by construction and every launch fails closed.

What this module does
---------------------
:func:`ensure_dotscitex_managed_by_git` adopts an EXISTING ``~/.scitex``
(resp. initialises a missing one) into a git repository with a managed
``.gitignore`` block that encodes the cross-package placement contract:

* ``.scitex/<pkg>/runtime/`` holds processes' live state (logs, sockets,
  session transcripts, pid files, caches). It is NEVER tracked, for any
  package, present or future — pattern-based, no per-package knowledge.
* Large artefacts (images, archives, databases) are never tracked either.
* Only package-declared track globs (specs, configs) are committable, and
  the default is deny: anything not matched stays untracked, so a commit
  can never sweep live secrets or caches into history.

Compatibility migration
-----------------------
Files that already live OUTSIDE ``<pkg>/runtime/`` but belong there (known
runtime filenames such as ``session.jsonl``, ``*.log``, ``*.pid``) are
MOVED under ``<pkg>/runtime/`` with a symlink left at the old path, so
running processes and tools keep working while history stays clean. The
move set is reported, never silent. The journal files of a database
(``*.db-wal``, ``*.db-shm``) stay beside their ``.db``; they are reported
as ``database_journals_kept``.

Fail-loud: missing ``git``, unresolvable home, or any git error raises.
This function never falls back to "unmanaged but pretending".
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path

from ._lock import managed_home_lock

#: Directory name managed under the user's home.
DOTSCITEX_DIRNAME = ".scitex"

#: Filenames that are runtime state wherever they appear (mirrors the
#: placement contract; the migration moves them under ``<pkg>/runtime/``).
_RUNTIME_FILENAMES = frozenset(
    {
        "session.jsonl",
        "heartbeat.json",
        "pid",
        "stdout.log",
        "stderr.log",
        "boot.stdout.log",
        "boot.stderr.log",
    }
)

#: Suffixes treated as runtime/large artefacts wherever they appear.
_RUNTIME_SUFFIXES = (".log", ".pid", ".sock", ".sif", ".tar.gz")

#: Journal files of an SQLite database. The journal holds saved rows that are
#: not in the ``.db`` yet, and SQLite looks for it only beside the ``.db``. So
#: these are ignored by git and reported, but never moved.
_DATABASE_JOURNAL_SUFFIXES = (".db-wal", ".db-shm")

#: Marker lines delimiting the block this module owns inside .gitignore.
_BLOCK_BEGIN = "# >>> scitex-dev: managed block (dotscitex_git) >>>"
_BLOCK_END = "# <<< scitex-dev: managed block (dotscitex_git) <<<"


#: Skill layout rules, emitted after the package track negations.
_SKILLS_RULES = (
    "!skills/*/private/**",
    "skills/*/public/",
    "skills/**/__pycache__/",
    "skills/**/*.pyc",
)


def _run_git(root: Path, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            # Fleet homes are capacity-split across mounts (e.g. the
            # agent-container subtree lives on a scratch LV while the
            # repo root sits on the container rootfs). Discovery must
            # cross that boundary: it is one logical tree, and every
            # call below already path-contains its target.
            env={**os.environ, "GIT_DISCOVERY_ACROSS_FILESYSTEM": "1"},
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            f"ensure_dotscitex_managed_by_git: git is unavailable: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(
            f"ensure_dotscitex_managed_by_git: "
            f"git {' '.join(args)} failed in {root}: "
            f"{detail[-800:]}"
        )
    return proc.stdout.strip()


def _managed_block(track: Iterable[str], extra_ignore: Iterable[str] = ()) -> str:
    """Build the .gitignore block: runtime contract + track negations."""
    lines = [_BLOCK_BEGIN]
    lines.append("# Placement contract: <pkg>/runtime/ is NEVER tracked.")
    lines.append("*/runtime/")
    lines.append("**/runtime/**")
    lines.append("# Large artefacts are never tracked either.")
    lines.append("*.sif")
    lines.append("*.tar.gz")
    lines.append("*.tgz")
    lines.append("*.db-wal")
    lines.append("*.db-shm")
    lines.append("*.sock")
    lines.append("*.pid")
    lines.append("*.log")
    lines.append("session.jsonl")
    lines.append("heartbeat.json")
    for pattern in sorted(set(extra_ignore)):
        lines.append(pattern)
    lines.append("# Default deny: only package-declared tracks commit.")
    lines.append("*")
    lines.append("!*/")
    lines.append("!.gitignore")
    for pattern in sorted(set(track)):
        lines.append(f"!{pattern}")
    # Skill layout (06_public-vs-private): private sources are tracked; the
    # generated public side and Python byte-code never are.
    lines.append("# Skills: track <pkg>/private/, ignore generated <pkg>/public/.")
    lines.extend(_SKILLS_RULES)
    # Final prune: `!*/` above re-includes EVERY directory so git can
    # traverse into tracked subdirs — which also re-opens ignored subtrees
    # to traversal, where nested agent repos (scratchpads, caches, often
    # with unborn HEADs that make `git add -A` die fatal) get discovered.
    # Re-excluding here with `/**` prunes those subtrees: an ignored
    # directory is never descended into, so nested repos inside stay
    # invisible. Directory ignores only — file patterns are unaffected
    # by `!*/` and need no second entry.
    lines.append("# Re-prune untraversable subtrees (see above).")
    lines.append("**/runtime/**")
    lines.append("skills/*/public/**")
    lines.append("skills/**/__pycache__/**")
    for pattern in sorted(set(extra_ignore)):
        if pattern.endswith("/"):
            lines.append(f"{pattern}**")
    lines.append(_BLOCK_END)
    return "\n".join(lines) + "\n"


def _merge_gitignore(path: Path, block: str) -> bool:
    """Merge our block into .gitignore, preserving user lines. Returns changed."""
    existing = path.read_text() if path.is_file() else ""
    if _BLOCK_BEGIN in existing and _BLOCK_END in existing:
        start = existing.index(_BLOCK_BEGIN)
        end = existing.index(_BLOCK_END) + len(_BLOCK_END)
        new = existing[:start] + block + existing[end:].lstrip("\n")
        if new == existing:
            return False
        path.write_text(new if new.endswith("\n") else new + "\n")
        return True
    new = (existing.rstrip("\n") + "\n\n" if existing.strip() else "") + block
    if new == existing:
        return False
    path.write_text(new)
    return True


def _migrate_runtime_files(
    root: Path,
    *,
    extra_ignore: Iterable[str] = (),
    packages: Iterable[str] | None = None,
    journals_kept: list[str] | None = None,
) -> list[str]:
    """Move stray runtime files under ``<pkg>/runtime/``, leaving symlinks.

    The placement contract is per top-level package dir: a runtime file at
    ``<pkg>/<rest...>`` moves to ``<pkg>/runtime/<rest...>`` (relative path
    preserved, so per-agent trees stay separated) with a symlink left at
    the old path. Files already under any ``runtime/`` component, inside
    ``.git``, or that are dirs/symlinks are never touched. An existing
    target is never clobbered. Returns the moved paths (``old -> new``).
    ``packages`` limits the moves to those package dirs; ``None`` means all.
    ``journals_kept`` collects the database journals that were left in place.

    Fleet symlink migration (2026-10-06): the tree may contain symlinks to
    per-host live state outside the repo. A candidate reached through such
    a link must be skipped: renaming it into the repo fails cross-device.
    """
    moved: list[str] = []
    root_real = root.resolve()
    ignored_dirs = tuple(pattern for pattern in extra_ignore if pattern.endswith("/"))
    only = None if packages is None else frozenset(packages)
    pkgs = sorted(
        p
        for p in root.iterdir()
        if p.is_dir()
        and not p.is_symlink()
        and p.name != ".git"
        and (only is None or p.name in only)
    )
    for pkg in pkgs:
        runtime_base = pkg / "runtime"
        # Prune before traversal: collecting rglob() first walks whole live
        # overlays/runtime trees and can consume gigabytes before filtering.
        candidates = []
        for directory, dirs, files in os.walk(pkg, followlinks=False):
            parent = Path(directory)
            dirs[:] = [
                name
                for name in dirs
                if name not in {"runtime", ".git"}
                and not (parent / name).is_symlink()
                and not any(
                    fnmatchcase(
                        (parent / name).relative_to(root).as_posix() + "/", pattern
                    )
                    for pattern in ignored_dirs
                )
            ]
            candidates.extend(parent / name for name in files)
        for child in sorted(candidates):
            # lstat first: is_dir() stats the target and raises when it is
            # unstatable (e.g. overlay symlink into /root); a symlink is
            # never a migration candidate, so skip without touching it.
            if child.is_symlink() or child.is_dir():
                continue
            try:
                child.resolve().relative_to(root_real)
            except (OSError, ValueError):
                continue  # reached via external state symlink: not ours
            if "runtime" in child.relative_to(pkg).parts:
                continue
            name = child.name
            if name.endswith(_DATABASE_JOURNAL_SUFFIXES):
                if journals_kept is not None:
                    journals_kept.append(child.relative_to(root).as_posix())
                continue
            is_runtime = name in _RUNTIME_FILENAMES or name.endswith(_RUNTIME_SUFFIXES)
            if not is_runtime:
                continue
            rel = child.relative_to(pkg)
            target = runtime_base / rel
            if target.exists() or target.is_symlink():
                continue  # already migrated; never clobber
            try:
                target.parent.resolve().relative_to(root_real)
            except (OSError, ValueError):
                continue  # migration target outside the repo: never move out
            target.parent.mkdir(parents=True, exist_ok=True)
            child.rename(target)
            child.symlink_to(target)
            moved.append(f"{pkg.name}/{rel} -> {pkg.name}/runtime/{rel}")
    return moved


def _index_has_staged_changes(root: Path) -> bool:
    """Whether the git index holds staged changes (name output decides).

    ``git diff --cached --name-only -z`` exits 0 with empty output for a
    clean tree and 0 with names listed when staged changes exist. Status 0
    is the ONLY valid answer — 1/2/128/unavailable/timeout all propagate
    through _run_git, whose message names the actual command so a failure
    cannot pass vacuously.
    """
    out = _run_git(root, "diff", "--cached", "--name-only", "-z")
    return bool(out)


def ensure_dotscitex_managed_by_git(
    home: str | Path | None = None,
    *,
    track: Iterable[str] = (),
    extra_ignore: Iterable[str] = (),
    commit: bool = True,
    commit_message: str = "scitex-dev: manage .scitex (specs + config)",
    actor_name: str = "scitex-dev",
    actor_email: str = "scitex-dev@local",
    migrate_packages: Iterable[str] | None = None,
) -> dict:
    """Adopt ``~/.scitex`` into git management; return the outcome envelope.

    Idempotent: safe to call on every launch path. A second call with no
    changes stages and commits nothing.

    ``migrate_packages`` names the packages whose stray runtime files may be
    moved (default: all). A caller that acts for one package should name it:
    other packages may have live writers and readers on those paths.

    Calls from several processes run one after another: git refuses a second
    writer, and one call could commit what another had just staged.
    """
    base = Path(os.path.expanduser(home) if home else "~").expanduser()
    root = base / DOTSCITEX_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    with managed_home_lock(root):
        initialized = not (root / ".git").exists()
        if initialized:
            _run_git(root, "init", "-q")

        track_list = sorted(set(track))
        extra_ignore = tuple(extra_ignore)
        gitignore_changed = _merge_gitignore(
            root / ".gitignore", _managed_block(track_list, extra_ignore)
        )
        journals_kept: list[str] = []
        moved = _migrate_runtime_files(
            root,
            extra_ignore=extra_ignore,
            packages=migrate_packages,
            journals_kept=journals_kept,
        )

        _run_git(root, "add", "-A")
        committed = False
        if commit and _index_has_staged_changes(root):
            _run_git(
                root,
                "-c",
                f"user.name={actor_name}",
                "-c",
                f"user.email={actor_email}",
                "commit",
                "-q",
                "-m",
                commit_message,
            )
            committed = True
        try:
            head = _run_git(root, "rev-parse", "HEAD")
        except RuntimeError:
            head = ""  # fresh repo, nothing trackable yet: initialized, uncommitted
        return {
            "root": str(root),
            "initialized": initialized,
            "gitignore_changed": gitignore_changed,
            "runtime_migrated": moved,
            "database_journals_kept": journals_kept,
            "committed": committed,
            "head": head,
            "clean": not bool(_run_git(root, "status", "--porcelain")),
        }
