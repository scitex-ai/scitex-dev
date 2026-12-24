"""A retired package next to its successor: the successor brings the skill.

The two small distributions are real, in tmp_path. Two unrelated packages with
one name stay an error; `test_installed_providers.py` holds that.
"""

from __future__ import annotations

import os
import sys
from functools import partial

import pytest
from scitex_dev._ecosystem._skills.installed_providers import discover_skill_packages
from scitex_dev._ecosystem._skills.skills import list_skills


@pytest.fixture
def site(tmp_path):
    """scitex-app and its successor scitex-sdk, both offering `scitex-app`."""
    site = tmp_path / "site"
    for owner, module in (("scitex-app", "old_app"), ("scitex-sdk", "new_sdk")):
        skill = site / module / "_skills" / "scitex-app"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"# Page of {owner}\n")
        dist = site / f"{owner.replace('-', '_')}-1.0.dist-info"
        dist.mkdir()
        (dist / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {owner}\nVersion: 1.0\n"
        )
        (dist / "entry_points.txt").write_text(
            f"[scitex_dev.skills]\nscitex-app = {module}\n"
        )
    keys = {
        "SCITEX_DIR": str(tmp_path / "state"),
        "SCITEX_DEV_KNOB_STATE": str(tmp_path / "knobs.json"),
    }
    saved_env = {key: os.environ.get(key) for key in keys}
    saved_path = sys.path[:]
    sys.path.insert(0, str(site))
    os.environ.update(keys)
    yield site
    sys.path[:] = saved_path
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_the_successor_of_a_retired_package_brings_the_skill(site):
    # Arrange
    discover = partial(discover_skill_packages, path=[site])
    # Act
    listed = list_skills(_discover_fn=discover)
    # Assert
    assert {name: entries[0]["owner"] for name, entries in listed.items()} == {
        "scitex-app": "scitex-sdk"
    }


def test_taking_the_successor_is_said_in_one_log_line(site, caplog):
    # Arrange
    caplog.set_level("WARNING")
    # Act
    discover_skill_packages(path=[site])
    # Assert
    assert [r.getMessage() for r in caplog.records] == [
        "Skills 'scitex-app' come from 'scitex-sdk', not from 'scitex-app', "
        "which it replaces. Uninstall 'scitex-app'."
    ]


def test_the_retired_package_can_still_be_read_by_its_name(site):
    # Arrange
    discover = partial(discover_skill_packages, owner="scitex-app", path=[site])
    # Act
    found = discover()
    # Assert
    assert found == {"scitex-app": "old_app"}
