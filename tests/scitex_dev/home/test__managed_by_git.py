#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for home._managed_by_git (real git, real tmp homes, no mocks)."""

from __future__ import annotations

import contextlib
import subprocess

import pytest
from pathlib import Path

from scitex_dev.home import ensure_dotscitex_managed_by_git

TRACK = ("agent-container/agents/*/spec.yaml", "agent-container/config.yaml")


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert proc.returncode == 0, proc.stderr[:200]
    return proc.stdout.strip()


def _seed_home(home: Path) -> None:
    scitex = home / ".scitex"
    (scitex / "agent-container" / "agents" / "demo").mkdir(parents=True)
    (scitex / "agent-container" / "agents" / "demo" / "spec.yaml").write_text("name: demo\n")
    (scitex / "agent-container" / "config.yaml").write_text("peers: {}\n")
    (scitex / "agent-container" / "agents" / "demo" / "session.jsonl").write_text("{}\n")
    (scitex / "agent-container" / "agents" / "demo" / "boot.stdout.log").write_text("x\n")
    (scitex / "cards").mkdir(parents=True)
    (scitex / "cards" / "token.secret").write_text("SECRET\n")



def test_adopt_home_initializes_git_repository(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert out["initialized"] is True


def test_adopt_home_commits_declared_specs(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert out["committed"] is True


def test_adopt_home_returns_commit_hash(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert len(str(out["head"])) == 40


def test_adopt_home_tracks_agent_spec(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert "agent-container/agents/demo/spec.yaml" in tracked


def test_adopt_home_tracks_package_config(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert "agent-container/config.yaml" in tracked


def test_adopt_home_tracks_gitignore_file(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert ".gitignore" in tracked


def test_adopt_home_excludes_session_and_logs(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert not any("session.jsonl" in t or ".log" in t for t in tracked)


def test_adopt_home_excludes_secret_files(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert not any("secret" in t for t in tracked)


def test_adopt_home_excludes_runtime_tree(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert not any("/runtime/" in t for t in tracked)


def test_migration_moves_session_into_runtime(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    demo = tmp_path / ".scitex" / "agent-container" / "agents" / "demo"
    # Assert
    assert (tmp_path / ".scitex" / "agent-container" / "runtime" / "agents" / "demo" / "session.jsonl").is_file()


def test_migration_leaves_legacy_session_symlink(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    demo = tmp_path / ".scitex" / "agent-container" / "agents" / "demo"
    # Assert
    assert (demo / "session.jsonl").is_symlink()


def test_migration_reports_session_move(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    demo = tmp_path / ".scitex" / "agent-container" / "agents" / "demo"
    # Assert
    assert any("session.jsonl" in m for m in out["runtime_migrated"])


def test_second_run_keeps_existing_repository(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["initialized"] is False


def test_second_run_creates_no_commit(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["committed"] is False


def test_second_run_preserves_commit_hash(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["head"] == first["head"]


def test_second_run_migrates_no_runtime(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["runtime_migrated"] == []


def test_second_run_leaves_clean_repository(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["clean"] is True


def test_dirty_spec_creates_new_commit(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    (tmp_path / ".scitex" / "agent-container" / "config.yaml").write_text("peers: {a: b}\n")
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["committed"] is True


def test_dirty_spec_moves_commit_hash(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    (tmp_path / ".scitex" / "agent-container" / "config.yaml").write_text("peers: {a: b}\n")
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["head"] != first["head"]


def test_dirty_spec_leaves_clean_repository(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    first = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    (tmp_path / ".scitex" / "agent-container" / "config.yaml").write_text("peers: {a: b}\n")
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["clean"] is True


def _make_nested_repo_with_debris(tmp_path):
    # Arrange wrapper: managed home + committed nested repo + untracked debris.
    # Returns (mid_head,) after settling the legitimate gitlink commit.
    _seed_home(tmp_path)
    ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    nested = tmp_path / ".scitex" / "agent-container" / ".old" / "preserved"
    nested.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(nested)], check=True, timeout=60)
    subprocess.run(["git", "-C", str(nested), "config", "user.email", "t@t"],
                   check=True, timeout=60)
    subprocess.run(["git", "-C", str(nested), "config", "user.name", "t"],
                   check=True, timeout=60)
    (nested / "kept.txt").write_text("kept\n")
    subprocess.run(["git", "-C", str(nested), "add", "-A"], check=True, timeout=60)
    subprocess.run(["git", "-C", str(nested), "commit", "-qm", "seed"],
                   check=True, timeout=60)
    mid = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    assert mid["committed"] is True
    (nested / "debris.tmp").write_text("junk\n")
    return mid["head"]


def test_nested_repo_noise_does_not_commit(tmp_path):
    # Arrange
    head_before = _make_nested_repo_with_debris(tmp_path)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["committed"] is False


def test_nested_repo_noise_keeps_head(tmp_path):
    # Arrange
    head_before = _make_nested_repo_with_debris(tmp_path)
    # Act
    second = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    # Assert
    assert second["head"] == head_before


def _write_git_shim(path: Path, real_git: str, codedir: Path) -> None:
    # Forwarding executable: delegates every invocation to the real git,
    # except the staged probe, which fails with the code in <codedir>/code
    # when that file exists. No environment control — file rendezvous only.
    path.write_text(
        "#!/bin/sh\n"
        'case " $* " in\n'
        '  *" diff --cached --name-only -z "*) codefile="'
        + str(codedir / "code")
        + '"\n'
        '    if [ -f "$codefile" ]; then code=$(cat "$codefile");'
        ' echo "fatal: injected" >&2; exit "$code"; fi;;\n'
        "esac\n"
        f'exec "{real_git}" "$@"\n'
    )
    path.chmod(0o755)


def _shim_repo(tmp_path):
    # Arrange wrapper: real repo + forwarding shim first on PATH via an
    # explicit context (no pytest fixtures inside helpers).
    # Returns (module, root, shimbits) where shimbits CM yields set_code.
    import os
    import shutil
    import scitex_dev.home._managed_by_git as m
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, timeout=60)
    real_git = shutil.which("git")
    assert real_git

    @contextlib.contextmanager
    def shimbits():
        shimdir = tmp_path / "shimbin"
        shimdir.mkdir(exist_ok=True)
        _write_git_shim(shimdir / "git", real_git, shimdir)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(shimdir) + os.pathsep + old_path
        try:
            yield shimdir
        finally:
            os.environ["PATH"] = old_path

    return m, root, shimbits


def _set_code(shimdir, code):
    codefile = shimdir / "code"
    if code is None:
        codefile.unlink(missing_ok=True)
    else:
        codefile.write_text(str(code))


def test_staged_probe_empty_index_is_false(tmp_path):
    # Arrange
    m, root, shimbits = _shim_repo(tmp_path)
    # Act
    with shimbits() as _:
        got = m._index_has_staged_changes(root)
    # Assert
    assert got is False


def test_staged_probe_whitespace_filename_is_true(tmp_path):
    # Arrange
    m, root, shimbits = _shim_repo(tmp_path)
    weird = root / "agent-container" / "agents" / "my agent"
    weird.mkdir(parents=True)
    (weird / "spec.yaml").write_text("name: weird\n")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, timeout=60)
    # Act
    with shimbits() as _:
        got = m._index_has_staged_changes(root)
    # Assert
    assert got is True


def test_staged_probe_exit_1_raises(tmp_path):
    # Arrange
    m, root, shimbits = _shim_repo(tmp_path)
    # Act
    with shimbits() as shimdir:
        _set_code(shimdir, 1)
        probe = lambda: m._index_has_staged_changes(root)
        # Assert
        with pytest.raises(RuntimeError, match="diff --cached --name-only"):
            probe()


def test_staged_probe_exit_2_raises(tmp_path):
    # Arrange
    m, root, shimbits = _shim_repo(tmp_path)
    # Act
    with shimbits() as shimdir:
        _set_code(shimdir, 2)
        probe = lambda: m._index_has_staged_changes(root)
        # Assert
        with pytest.raises(RuntimeError, match="diff --cached --name-only"):
            probe()


def test_staged_probe_exit_128_raises(tmp_path):
    # Arrange
    m, root, shimbits = _shim_repo(tmp_path)
    # Act
    with shimbits() as shimdir:
        _set_code(shimdir, 128)
        probe = lambda: m._index_has_staged_changes(root)
        # Assert
        with pytest.raises(RuntimeError, match="diff --cached --name-only"):
            probe()


def test_adoption_preserves_user_ignore_pattern(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    _git(root, "init", "-q") if False else subprocess.run(
            ["git", "init", "-q", str(root)], check=True, timeout=60
        )
    (root / ".gitignore").write_text("# my own\n*.bak\n")
    # Act
    ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    text = (root / ".gitignore").read_text()
    # Assert
    assert "*.bak" in text


def test_adoption_adds_managed_ignore_block(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    root = tmp_path / ".scitex"
    _git(root, "init", "-q") if False else subprocess.run(
            ["git", "init", "-q", str(root)], check=True, timeout=60
        )
    (root / ".gitignore").write_text("# my own\n*.bak\n")
    # Act
    ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    text = (root / ".gitignore").read_text()
    # Assert
    assert "scitex-dev: managed block" in text


def test_extra_ignore_still_commits_specs(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    overlay = tmp_path / ".scitex" / "agent-container" / "containers" / "overlays" / "demo"
    overlay.mkdir(parents=True)
    (overlay / "rootfs.img").write_text("BINARY\n")
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert out["committed"] is True


def test_extra_ignore_excludes_overlay_files(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    overlay = tmp_path / ".scitex" / "agent-container" / "containers" / "overlays" / "demo"
    overlay.mkdir(parents=True)
    (overlay / "rootfs.img").write_text("BINARY\n")
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert not any("overlays" in t for t in tracked)


def test_extra_ignore_keeps_agent_spec(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    overlay = tmp_path / ".scitex" / "agent-container" / "containers" / "overlays" / "demo"
    overlay.mkdir(parents=True)
    (overlay / "rootfs.img").write_text("BINARY\n")
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert "agent-container/agents/demo/spec.yaml" in tracked


def test_custom_commit_message_is_used(tmp_path):
    # Arrange
    _seed_home(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(tmp_path, track=TRACK, commit_message="sac: adopt home specs")
    msg = _git(tmp_path / ".scitex", "log", "--format=%s", "-1")
    # Assert
    assert msg == "sac: adopt home specs"


def test_nested_ignored_repo_allows_home_commit(tmp_path):
    # Arrange
    import subprocess
    _seed_home(tmp_path)
    nest = tmp_path / ".scitex" / "agent-container" / "containers" / "ov" / "scratchpad" / "proj"
    nest.mkdir(parents=True)
    (nest / "notes.txt").write_text("work\n")
    subprocess.run(["git", "init", "-q", str(nest)], check=True, timeout=60)
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert out["committed"] is True


def test_nested_ignored_repo_stays_untracked(tmp_path):
    # Arrange
    import subprocess
    _seed_home(tmp_path)
    nest = tmp_path / ".scitex" / "agent-container" / "containers" / "ov" / "scratchpad" / "proj"
    nest.mkdir(parents=True)
    (nest / "notes.txt").write_text("work\n")
    subprocess.run(["git", "init", "-q", str(nest)], check=True, timeout=60)
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert not any("containers" in t for t in tracked)


def test_nested_ignored_repo_keeps_agent_spec(tmp_path):
    # Arrange
    import subprocess
    _seed_home(tmp_path)
    nest = tmp_path / ".scitex" / "agent-container" / "containers" / "ov" / "scratchpad" / "proj"
    nest.mkdir(parents=True)
    (nest / "notes.txt").write_text("work\n")
    subprocess.run(["git", "init", "-q", str(nest)], check=True, timeout=60)
    # Act
    out = ensure_dotscitex_managed_by_git(
            tmp_path, track=TRACK, extra_ignore=("agent-container/containers/",)
        )
    root = tmp_path / ".scitex"
    tracked = set(_git(root, "ls-files").split())
    # Assert
    assert "agent-container/agents/demo/spec.yaml" in tracked


def test_nested_runtime_repo_allows_home_commit(tmp_path):
    # Arrange
    import subprocess
    _seed_home(tmp_path)
    nest = tmp_path / ".scitex" / "agent-container" / "runtime" / "sess" / "repo"
    nest.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(nest)], check=True, timeout=60)
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(tmp_path / ".scitex", "ls-files").split())
    # Assert
    assert out["committed"] is True


def test_nested_runtime_repo_stays_untracked(tmp_path):
    # Arrange
    import subprocess
    _seed_home(tmp_path)
    nest = tmp_path / ".scitex" / "agent-container" / "runtime" / "sess" / "repo"
    nest.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(nest)], check=True, timeout=60)
    # Act
    out = ensure_dotscitex_managed_by_git(tmp_path, track=TRACK)
    tracked = set(_git(tmp_path / ".scitex", "ls-files").split())
    # Assert
    assert not any("/runtime/" in t for t in tracked)


def test_explicitly_excluded_live_state_is_not_migrated(tmp_path):
    # Arrange
    from scitex_dev.home._managed_by_git import _migrate_runtime_files

    root = tmp_path / ".scitex"
    overlay = root / "agent-container/containers/overlay/upper"
    overlay.mkdir(parents=True)
    live_pid = overlay / "worker.pid"
    live_pid.write_text("123\n")
    stray = root / "agent-container/stray.pid"
    stray.write_text("456\n")

    # Act
    moved = _migrate_runtime_files(root, extra_ignore=("agent-container/containers/",))
    # Assert
    assert (live_pid.read_text(), live_pid.is_symlink(),
            stray.is_symlink(), len(moved)) == ("123\n", False, True, 1)


def test_migrate_runtime_files_skips_external_state_symlinks(tmp_path):
    # Arrange
    from scitex_dev.home._managed_by_git import _migrate_runtime_files

    root = tmp_path / "dotscitex"
    pkg = root / "agent-container"
    (pkg / "agents").mkdir(parents=True)
    outside = tmp_path / "state"
    (outside / "agent-container").mkdir(parents=True)
    probe = outside / "agent-container" / "heartbeat.json"
    probe.write_text("{}")
    (pkg / "runtime").symlink_to(
        outside / "agent-container", target_is_directory=True
    )
    # Act
    moved = _migrate_runtime_files(root)
    # Assert
    assert moved == []


def test_migrate_runtime_files_skips_unstatable_symlink_targets(tmp_path):
    # Arrange
    from scitex_dev.home._managed_by_git import _migrate_runtime_files

    root = tmp_path / "dotscitex"
    leaf = root / "agent-container" / "containers" / "overlays" / "x" / "upper" / "bin"
    leaf.mkdir(parents=True)
    vault = tmp_path / "vault"
    vault.mkdir()
    probe = vault / "python"
    probe.write_text("x")
    vault.chmod(0)
    (leaf / "python").symlink_to(probe)
    try:
        # Act
        moved = _migrate_runtime_files(root)
    finally:
        vault.chmod(0o755)
    # Assert
    assert moved == []


def _two_packages_with_logs(tmp_path):
    for package in ("mine", "other"):
        folder = tmp_path / ".scitex" / package / "logs"
        folder.mkdir(parents=True)
        (folder / "run.log").write_text("line\n")
    return tmp_path


def test_only_named_packages_are_migrated(tmp_path):
    # Arrange
    home = _two_packages_with_logs(tmp_path)
    # Act
    result = ensure_dotscitex_managed_by_git(home, migrate_packages=("mine",))
    # Assert
    assert result["runtime_migrated"] == [
        "mine/logs/run.log -> mine/runtime/logs/run.log"
    ]


def test_an_unnamed_package_keeps_its_live_file(tmp_path):
    # Arrange
    home = _two_packages_with_logs(tmp_path)
    # Act
    ensure_dotscitex_managed_by_git(home, migrate_packages=("mine",))
    # Assert
    assert not (home / ".scitex/other/logs/run.log").is_symlink()


def test_all_packages_are_migrated_by_default(tmp_path):
    # Arrange
    home = _two_packages_with_logs(tmp_path)
    # Act
    result = ensure_dotscitex_managed_by_git(home)
    # Assert
    assert len(result["runtime_migrated"]) == 2
