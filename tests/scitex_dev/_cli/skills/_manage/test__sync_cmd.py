"""`skills sync` with small real packages, a real installer and a HOME in tmp_path."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from scitex_dev._cli.skills._manage._layout_install import _owners
from scitex_dev._cli.skills._manage._sync_cmd import register

ONE = "scitex-synctest-one"
TWO = "scitex-synctest-two"
ORPHAN = "scitex-synctest-orphan"


class Site:
    """An installed-packages folder and the home of the person who uses it."""

    def __init__(self, tmp_path: Path):
        self.home = tmp_path / "home"
        self.site = tmp_path / "site"
        self.site.mkdir()
        (self.home / ".claude").mkdir(parents=True)
        self.shown = self.home / ".scitex" / "skills"

    def package(self, name: str, *skills: str, version="1.0", declare=None) -> None:
        module = name.replace("-", "_")
        for skill in skills:
            folder = self.site / module / "_skills" / skill
            (folder / "scripts").mkdir(parents=True, exist_ok=True)
            page = f"---\nname: {skill}\n---\n# {skill} of {name}\n"
            (folder / "SKILL.md").write_text(page)
            (folder / "01_more.md").write_text("# More\n")
            script = folder / "scripts" / "run.sh"
            script.write_text("#!/bin/sh\n")
            script.chmod(0o755)
        info = self.site / f"{module}-1.0.dist-info"
        info.mkdir(exist_ok=True)
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        )
        entries = "".join(f"{s} = {module}\n" for s in declare or skills)
        (info / "entry_points.txt").write_text(f"[scitex_dev.skills]\n{entries}")

    def source(self, name: str, page: str) -> Path:
        return self.site / name.replace("-", "_") / "_skills" / name / page

    def copy(self, name: str, page: str = "") -> Path:
        return self.shown / name.removeprefix("scitex-") / "public" / name / page

    def snapshot(self) -> list:
        return sorted(
            (str(p), p.lstat().st_ino, p.lstat().st_mtime_ns)
            for p in [self.home, *self.home.rglob("*")]
        )


@pytest.fixture
def site(tmp_path):
    site = Site(tmp_path)
    keys = {
        "HOME": str(site.home),
        "SCITEX_DIR": str(site.home / ".scitex"),
        "SCITEX_DEV_KNOB_STATE": str(tmp_path / "knobs.json"),
    }
    saved_env = {key: os.environ.get(key) for key in keys}
    saved_path = sys.path[:]
    sys.path.insert(0, str(site.site))
    os.environ.update(keys)
    yield site
    sys.path[:] = saved_path
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture
def sync():
    @click.group()
    def skills():
        pass

    register(skills)

    def run(package, *flags):
        chosen = ["--package", package] if package else []
        return CliRunner().invoke(skills, ["sync", *chosen, *flags])

    return run


def test_check_lists_an_installed_skill_that_is_not_shown(site, sync):
    # Arrange
    site.package(ONE, ONE)
    # Act
    result = sync(ONE, "--check")
    # Assert
    assert (result.exit_code, result.output) == (
        1,
        f"{ONE}/{ONE}: installed 1.0, shown none\n",
    )


def test_a_package_installed_later_is_shown_by_a_plain_sync(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.package(TWO, TWO)
    # Act
    sync(None)
    # Assert
    assert (site.home / ".agents" / "skills" / TWO / "SKILL.md").is_file()


def test_a_package_whose_skills_are_switched_off_is_not_shown(site, sync):
    # Arrange
    site.package(ONE, ONE)
    knobs = Path(os.environ["SCITEX_DEV_KNOB_STATE"])
    knobs.write_text(json.dumps({"skills": {ONE: False}}))
    # Act
    sync(None)
    # Assert
    assert not site.copy(ONE).exists()


def test_check_changes_nothing(site, sync):
    # Arrange
    site.package(ONE, ONE)
    before = site.snapshot()
    # Act
    sync(ONE, "--check")
    # Assert
    assert site.snapshot() == before


def test_dry_run_changes_nothing(site, sync):
    # Arrange
    site.package(ONE, ONE)
    before = site.snapshot()
    # Act
    sync(ONE, "--dry-run")
    # Assert
    assert site.snapshot() == before


def test_check_is_current_after_a_sync(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    # Act
    result = sync(ONE, "--check")
    # Assert
    assert (result.exit_code, result.output) == (
        0,
        "All installed skill copies match their packages.\n",
    )


def test_a_release_without_a_changed_page_is_current(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.package(ONE, ONE, version="1.1")
    # Act
    result = sync(ONE, "--check")
    # Assert
    assert result.exit_code == 0


def test_check_names_the_page_and_both_versions(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.package(ONE, ONE, version="1.1")
    site.source(ONE, "01_more.md").write_text("# More, and new\n")
    # Act
    result = sync(ONE, "--check")
    # Assert
    assert (result.exit_code, result.output) == (
        1,
        f"{ONE}/{ONE}: installed 1.1, shown 1.0 (01_more.md)\n",
    )


def test_check_sees_a_changed_file_that_is_not_a_page(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.source(ONE, "scripts/run.sh").write_text("#!/bin/sh\necho new\n")
    # Act
    result = sync(ONE, "--check")
    # Assert
    assert "(scripts/run.sh)" in result.output


def test_sync_copies_a_script_that_can_still_be_run(site, sync):
    # Arrange
    site.package(ONE, ONE)
    # Act
    sync(ONE)
    # Assert
    assert os.access(site.copy(ONE, "scripts/run.sh"), os.X_OK)


def test_sync_shows_the_new_page(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.source(ONE, "01_more.md").write_text("# New\n")
    # Act
    sync(ONE)
    # Assert
    assert site.copy(ONE, "01_more.md").read_text().endswith("# New\n")


def test_second_sync_writes_nothing(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    before = site.snapshot()
    # Act
    sync(ONE)
    # Assert
    assert site.snapshot() == before


def test_sync_removes_a_skill_the_package_dropped(site, sync):
    # Arrange
    site.package(ONE, ONE, ORPHAN)
    sync(ONE)
    (site.site / ONE.replace("-", "_") / "_skills" / ORPHAN / "SKILL.md").unlink()
    site.package(ONE, ONE)
    # Act
    sync(ONE)
    # Assert
    assert not site.copy(ONE).with_name(ORPHAN).exists()


def test_sync_repairs_a_deleted_agent_link(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    link = site.home / ".claude" / "skills" / ONE
    link.unlink()
    # Act
    sync(ONE)
    # Assert
    assert (link / "SKILL.md").is_file()


def test_page_edited_by_hand_stays(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.copy(ONE, "SKILL.md").write_text("my own text")
    # Act
    sync(ONE)
    # Assert
    assert site.copy(ONE, "SKILL.md").read_text() == "my own text"


def test_page_edited_by_hand_is_named(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    site.copy(ONE, "SKILL.md").write_text("my own text")
    # Act
    result = sync(ONE)
    # Assert
    assert (result.exit_code, f"{site.copy(ONE)}: edited by hand" in result.output) == (
        1,
        True,
    )


def test_page_put_next_to_ours_by_hand_is_named(site, sync):
    # Arrange
    site.package(ONE, ONE)
    sync(ONE)
    mine = site.copy(ONE).with_name("mine")
    mine.mkdir()
    # Act
    result = sync(ONE)
    # Assert
    assert f"left as it is: {mine}: put there by hand" in result.output


def test_agent_folder_of_a_person_stays_and_is_named(site, sync):
    # Arrange
    site.package(ONE, ONE)
    mine = site.home / ".agents" / "skills" / ONE
    mine.mkdir(parents=True)
    # Act
    result = sync(ONE)
    # Assert
    assert (mine.is_symlink(), f"left as it is: {mine}" in result.output) == (
        False,
        True,
    )


def test_skill_of_two_packages_names_both(site, sync):
    # Arrange
    site.package(ONE, ONE)
    site.package(TWO, TWO, ONE)
    # Act
    result = sync(ONE)
    # Assert
    assert (result.exit_code, f"declared by {ONE}, {TWO}" in result.output) == (0, True)


@pytest.fixture
def pair(site, tmp_path):
    """`site`, where only the test installs scitex-app and scitex-sdk."""
    names = ("scitex_app", "scitex_sdk", "scitex_ui")
    for at, entry in enumerate(sys.path):
        folder = Path(entry or ".")
        if any(any(folder.glob(f"{name}-*.dist-info")) for name in names):
            view = tmp_path / f"path-{at}"
            view.mkdir()
            for item in folder.iterdir():
                if not item.name.startswith(names):
                    (view / item.name).symlink_to(item)
            sys.path[at] = str(view)
    return site  # which puts sys.path back


@pytest.fixture
def successor(pair, sync):
    """The page agents read when scitex-sdk is installed next to scitex-app."""

    def shown(*, retired_first: bool) -> tuple[int, str]:
        pair.package("scitex-app", "scitex-app")
        if retired_first:
            sync("scitex-app")
        pair.package("scitex-sdk", "scitex-sdk", "scitex-app")
        result = sync(None)
        page = pair.home / ".agents" / "skills" / "scitex-app" / "SKILL.md"
        return result.exit_code, page.read_text().splitlines()[-1]

    return shown


@pytest.mark.parametrize("retired_first", [False, True])
def test_the_successor_of_a_retired_package_brings_the_page(successor, retired_first):
    # Arrange
    expected = (0, "# scitex-app of scitex-sdk")
    # Act
    shown = successor(retired_first=retired_first)
    # Assert
    assert shown == expected


def test_install_takes_the_successor_like_sync(pair):
    # Arrange
    pair.package("scitex-app", "scitex-app")
    pair.package("scitex-sdk", "scitex-sdk", "scitex-app")
    # Act
    owners, _, _ = _owners("scitex-app", "installed", pair.shown)
    # Assert
    assert owners == {"scitex-sdk": ["scitex-app", "scitex-sdk"]}


def test_skill_of_two_packages_without_an_owner_fails(site, sync):
    # Arrange
    site.package(ONE, ONE, ORPHAN)
    site.package(TWO, TWO, ORPHAN)
    # Act
    result = sync(ONE)
    # Assert
    assert (result.exit_code, "skipped by all" in result.output) == (1, True)


def test_the_other_skills_are_shown_in_spite_of_a_conflict(site, sync):
    # Arrange
    site.package(ONE, ONE, ORPHAN)
    site.package(TWO, TWO, ORPHAN)
    # Act
    sync(ONE)
    # Assert
    assert site.copy(ONE, "SKILL.md").is_file()


def test_undeclared_skill_of_two_packages_gets_no_link(site, sync):
    # Arrange
    site.package(ONE, ONE, ORPHAN, declare=[ONE])
    site.package(TWO, TWO, ORPHAN, declare=[TWO])
    sync(ONE)
    # Act
    result = sync(TWO)
    # Assert
    assert (result.exit_code, "skill name is not unique" in result.output) == (1, True)


def test_unknown_package_is_an_error(site, sync):
    # Arrange
    name = "scitex-synctest-none"
    # Act
    result = sync(name, "--check")
    # Assert
    assert (result.exit_code, name in result.output) == (1, True)
