"""Placement audit (SL-001 / SL-002) on a real tmp SciTeX directory."""

from __future__ import annotations

from pathlib import Path

from scitex_dev._ecosystem._skills.layout_audit import audit_layout
from scitex_dev.skill_registry import MANIFEST_NAME


def _skill_md(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text("# x\n")
    return path / "SKILL.md"


def test_well_placed_tree_has_no_findings(tmp_path):
    # Arrange
    _skill_md(tmp_path / "skills" / "io" / "public" / "scitex-io")
    _skill_md(tmp_path / "skills" / "dev" / "public" / "general" / "03_interface")
    _skill_md(tmp_path / "skills" / "orochi" / "private" / "scitex-orochi-private")
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert findings == []


def test_old_shared_skills_home_is_flagged(tmp_path):
    # Arrange
    stray = _skill_md(
        tmp_path / "orochi" / "shared" / "skills" / "scitex-orochi-private"
    )
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert [(f.code, f.path) for f in findings] == [("SL-001", stray)]


def test_skill_directly_under_pkg_is_flagged(tmp_path):
    # Arrange
    _skill_md(tmp_path / "skills" / "io" / "scitex-io")
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert [f.code for f in findings] == ["SL-001"]


def test_allow_list_accepts_extra_root(tmp_path):
    # Arrange
    _skill_md(tmp_path / "agent-container" / ".agents" / "skills" / "ywatanabe")
    # Act
    findings = audit_layout(tmp_path, allow=["agent-container/.agents"])
    # Assert
    assert findings == []


def test_generated_public_index_is_accepted(tmp_path):
    # Arrange
    public = tmp_path / "skills" / "dev" / "public"
    _skill_md(public)
    (public / MANIFEST_NAME).write_text("{}")
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert findings == []


def test_private_skill_on_public_side_is_flagged(tmp_path):
    # Arrange
    _skill_md(tmp_path / "skills" / "orochi" / "public" / "scitex-orochi-private")
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert [f.code for f in findings] == ["SL-002"]


def test_personal_skill_on_public_side_is_flagged(tmp_path):
    # Arrange
    _skill_md(
        tmp_path / "skills" / "notification" / "public" / "ywatanabe-email-notify"
    )
    # Act
    findings = audit_layout(tmp_path)
    # Assert
    assert [f.code for f in findings] == ["SL-002"]


def test_personal_names_are_configurable(tmp_path):
    # Arrange
    _skill_md(
        tmp_path / "skills" / "notification" / "public" / "ywatanabe-email-notify"
    )
    # Act
    findings = audit_layout(tmp_path, personal=("someone",))
    # Assert
    assert findings == []
