"""The release publisher refuses to push a tag whose commit is not on develop.

Tag-triggered publish workflows refuse a tag whose commit is not on the develop
history; by then the tag is already public. These tests use real local Git
repositories: a bare ``origin`` with ``develop`` and ``main`` branches and a
clone. Nothing contacts GitHub or PyPI.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from scitex_dev._release.publisher import SYNC_DEVELOP_FIRST, publish_release

TAGS_WORKFLOW = "name: Pub\non:\n  push:\n    tags:\n      - 'v*'\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, name: str) -> None:
    (repo / name).write_text(name + "\n")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", name)


def _clone_with_develop_and_main(tmp_path: Path) -> tuple[Path, Path]:
    """Origin has develop; main carries one extra commit (a release merge)."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-q", str(origin)], check=True)
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    _git(work, "config", "user.email", "t@t.t")
    _git(work, "config", "user.name", "t")
    # A temporary repo: keep host-wide Git hooks (which may refuse pushes to
    # main) out of the fixture setup.
    no_hooks = tmp_path / "no-hooks"
    no_hooks.mkdir()
    _git(work, "config", "core.hooksPath", str(no_hooks))
    _git(work, "checkout", "-q", "-b", "develop")
    wf = work / ".github" / "workflows" / "publish-pypi.yml"
    wf.parent.mkdir(parents=True)
    wf.write_text(TAGS_WORKFLOW)
    _commit(work, "README.md")
    _git(work, "push", "-q", "origin", "develop")
    _git(work, "checkout", "-q", "-b", "main")
    _commit(work, "release-merge.txt")
    _git(work, "push", "-q", "origin", "main")
    return origin, work


def _remote_tags(origin: Path) -> str:
    return _git(origin, "tag", "--list")


def test_tag_on_develop_is_pushed(tmp_path):
    # Arrange
    origin, work = _clone_with_develop_and_main(tmp_path)
    _git(work, "checkout", "-q", "develop")
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _remote_tags(origin) == "v1.2.3"


def test_tag_only_on_main_is_refused(tmp_path):
    # Arrange
    _origin, work = _clone_with_develop_and_main(tmp_path)
    # Act
    rep = publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert any(SYNC_DEVELOP_FIRST in why for _step, why in rep.failed)


def test_refused_tag_is_not_pushed(tmp_path):
    # Arrange
    origin, work = _clone_with_develop_and_main(tmp_path)
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _remote_tags(origin) == ""


def test_refused_tag_is_not_created_locally(tmp_path):
    # Arrange
    _origin, work = _clone_with_develop_and_main(tmp_path)
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _git(work, "tag", "--list") == ""


def test_refusal_message_is_the_documented_text():
    # Arrange
    expected = "sync main->develop first"
    # Act
    actual = SYNC_DEVELOP_FIRST
    # Assert
    assert actual == expected


def test_dry_run_reports_the_refusal_too(tmp_path):
    # Arrange
    _origin, work = _clone_with_develop_and_main(tmp_path)
    # Act
    rep = publish_release(work, "1.2.3", dry_run=True)
    # Assert
    assert any(SYNC_DEVELOP_FIRST in why for _step, why in rep.failed)


def test_after_syncing_main_into_develop_the_tag_is_pushed(tmp_path):
    # Arrange
    origin, work = _clone_with_develop_and_main(tmp_path)
    _git(work, "checkout", "-q", "develop")
    _git(work, "merge", "-q", "--no-edit", "main")
    _git(work, "push", "-q", "origin", "develop")
    _git(work, "checkout", "-q", "main")
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _remote_tags(origin) == "v1.2.3"


def test_origin_without_develop_skips_the_check(tmp_path):
    # Arrange
    origin, work = _clone_with_develop_and_main(tmp_path)
    _git(origin, "branch", "-D", "develop")
    # Act
    rep = publish_release(work, "1.2.3", dry_run=True)
    # Assert
    assert any("ancestry check skipped" in s for s in rep.skipped)


def _off_develop_with_an_origin_that_cannot_be_fetched(tmp_path):
    """HEAD is not on develop; pushes still reach the origin."""
    origin, work = _clone_with_develop_and_main(tmp_path)
    _git(work, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    _git(work, "remote", "set-url", "--push", "origin", str(origin))
    return origin, work


def test_no_tag_reaches_origin_when_it_cannot_be_fetched(tmp_path):
    # Arrange
    origin, work = _off_develop_with_an_origin_that_cannot_be_fetched(tmp_path)
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _remote_tags(origin) == ""


def test_no_local_tag_is_made_when_origin_cannot_be_fetched(tmp_path):
    # Arrange
    _origin, work = _off_develop_with_an_origin_that_cannot_be_fetched(tmp_path)
    # Act
    publish_release(work, "1.2.3", dry_run=False, emit_fn=lambda *a, **k: None)
    # Assert
    assert _git(work, "tag", "--list") == ""


def test_an_origin_that_cannot_be_fetched_is_the_named_failure(tmp_path):
    # Arrange
    _origin, work = _off_develop_with_an_origin_that_cannot_be_fetched(tmp_path)
    # Act
    rep = publish_release(work, "1.2.3", dry_run=True)
    # Assert
    assert any("origin cannot be read" in why for _step, why in rep.failed)


def test_an_unreachable_origin_is_not_said_to_have_no_develop(tmp_path):
    # Arrange
    _origin, work = _off_develop_with_an_origin_that_cannot_be_fetched(tmp_path)
    # Act
    rep = publish_release(work, "1.2.3", dry_run=True)
    # Assert
    assert not any("no develop" in line for line in rep.skipped)
