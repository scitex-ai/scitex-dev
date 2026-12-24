#!/usr/bin/env python3
"""§1 findings about the umbrella must name the package that ships its code.

THE DEFECT THESE TESTS PIN
--------------------------
`_check_bridge_pattern` grades the files of `scitex/_mcp/`, which ship in the
UMBRELLA distribution. It used to report the verdict against whichever package
was being audited, at error-tier `§1`, inside that package's REQUIRED merge
gate. scitex-io could not fix such a finding: the file is not in its
repository and it does not declare the umbrella as a dependency.

THE CONTROL, measured before that change: scitex-io PR #167 resolved no
`scitex==` in its dependency set and showed NO §1 at all in its CI
headline, from the same repository and the same rule. A finding that appears
or vanishes with the umbrella of that job is a fact about the environment, not
about the package being graded.

WHY BOTH DIRECTIONS ARE HERE
----------------------------
A guard that has only seen the compliant case is untested, and a check that
does not look is an ecosystem-wide silent disable that looks green. That
happened: the rule read `scitex/_mcp_tools/`, which scitex 2.30.2 removed. So
these tests also hold that the rule gives its reason when it cannot look.

The umbrella is a real folder written by the test and read by the real reader,
because the umbrella is not installed in every environment these tests run in.
Whether the package has a server comes through the `resolve_mcp_server` seam.
"""

from __future__ import annotations

import pytest

from scitex_dev._cli.audit._summary._audit import Violation
from scitex_dev._cli.audit._summary._mcp_bridge import (
    BRIDGE_OWNER,
    _check_bridge_pattern,
)
from scitex_dev._cli.audit._summary._mcp_umbrella import read_umbrella
from scitex_dev._cli.audit._summary._severity import (
    RULE_SEVERITY,
    max_severity,
    severity_of,
)

#: `scitex/_mcp/__init__.py`, reduced to what the audit reads.
LOOP = (
    '_MCP_PATH_CANDIDATES = ("_mcp_server", "mcp_server")\n'
    '_MCP_ATTR_CANDIDATES = ("mcp", "server")\n'
)

#: A mount that works with FastMCP 2.x only.
BAD_MOUNT = "def register(mcp, sub):\n    mcp.mount(sub)\n"

#: The other §1 shape: tools written by hand instead of a mount.
HAND_WRAP = (
    "def register(mcp):\n"
    "    @mcp.tool()\n"
    "    async def io_save(path: str) -> str:\n"
    "        from {module} import save\n"
    "        return save(path)\n"
)

SAFE_MOUNT = (
    "from ._compat import safe_mount\n"
    "def register(mcp, sub):\n"
    "    safe_mount(mcp, sub, namespace='io')\n"
)


def _server_everywhere(package, *places):
    """The package has a server, and the umbrella finds it."""
    return object()


def _server_out_of_sight(package, *places):
    """The package has a server, but not where the umbrella looks."""
    return None if places else object()


def _no_server(package, *places):
    return None


@pytest.fixture
def findings(tmp_path):
    """Run the real rule over a real umbrella folder as if auditing `package`."""

    def run(
        package: str, source: str, resolve_mcp_server=_server_everywhere
    ) -> list[Violation]:
        folder = tmp_path / "_mcp"
        folder.mkdir()
        (folder / "__init__.py").write_text(LOOP)
        (folder / "_extra.py").write_text(
            source.replace("{module}", package.replace("-", "_"))
        )
        out: list[Violation] = []
        _check_bridge_pattern(
            package,
            out,
            read_installed_umbrella=lambda: read_umbrella(tmp_path),
            resolve_mcp_server=resolve_mcp_server,
        )
        return out

    return run


class TestTheOwnerIsStillFlagged:
    """Direction 1 — the guard still bites the package that ships the file.

    SCOPE: these prove the owner branch GRADES correctly when it is
    entered. Nothing enters it today: `_mcp_audit._MCP_AUDIT_SKIP_PACKAGES`
    skips `scitex` before any rule runs.
    """

    def test_a_bad_bridge_in_the_owners_own_audit_is_reported(self, findings):
        # Arrange
        package = BRIDGE_OWNER
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert len(out) == 1

    def test_the_owners_finding_keeps_the_gating_rule_id(self, findings):
        # Arrange
        package = BRIDGE_OWNER
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert out[0].rule == "§1"

    def test_the_owners_finding_names_the_owner_as_its_subject(self, findings):
        # Arrange
        package = BRIDGE_OWNER
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert out[0].command == BRIDGE_OWNER

    def test_the_owners_finding_is_error_tier(self, findings):
        """Error tier is what fails a gate — the owner CAN fix this file."""
        # Arrange
        package = BRIDGE_OWNER
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert severity_of(out[0]) == "error"

    def test_the_owners_hand_wrap_finding_is_error_tier_too(self, findings):
        """Both §1 shapes, not just the one the io incident happened to hit."""
        # Arrange
        package = BRIDGE_OWNER
        # Act
        out = findings(package, HAND_WRAP)
        # Assert
        assert severity_of(out[0]) == "error"


class TestABystanderIsNotGatedOnIt:
    """Direction 2 — a package that merely imported a bad umbrella."""

    def test_the_finding_is_still_reported(self, findings):
        """Not dropped. Silencing it would be the green-by-absence 'fix'."""
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert len(out) == 1

    def test_the_finding_is_attributed_to_the_umbrella(self, findings):
        """`command` is what the printed line names — it must say `scitex`."""
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert out[0].command == BRIDGE_OWNER

    def test_the_finding_carries_the_warn_tier_sibling_rule(self, findings):
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert out[0].rule == "§1u"

    def test_the_finding_is_warn_tier(self, findings):
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert severity_of(out[0]) == "warn"

    def test_the_bystanders_gate_stays_green(self, findings):
        """`run_audit_mcp` returns `1 if max_severity(...) == "error" else 0`.

        This is that decision, taken over the real finding the real rule
        produced — the exit code audit-all aggregates and the required
        check reads.
        """
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert max_severity(out) != "error"

    def test_the_hand_wrap_shape_is_downgraded_for_a_bystander_too(self, findings):
        # Arrange
        package = "scitex-audio"
        # Act
        out = findings(package, HAND_WRAP)
        # Assert
        assert severity_of(out[0]) == "warn"

    def test_the_message_still_carries_the_remedy(self, findings):
        """A downgrade that loses the fix instruction is a worse report."""
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert "safe_mount" in out[0].message

    def test_the_message_says_which_repository_to_fix_it_in(self, findings):
        """The reader of scitex-io's CI must not go looking in scitex-io."""
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert f"Fix it in the `{BRIDGE_OWNER}` repository" in out[0].message

    def test_the_message_names_the_bystander_as_unable_to_fix_it(self, findings):
        # Arrange
        package = "scitex-io"
        # Act
        out = findings(package, BAD_MOUNT)
        # Assert
        assert "`scitex-io` cannot" in out[0].message


class TestTheSiblingRuleIsRegistered:
    """An unregistered rule id defaults to `warn` silently — declare it."""

    def test_the_sibling_rule_has_a_declared_severity(self):
        # Arrange
        table = RULE_SEVERITY
        # Act
        declared = "§1u" in table
        # Assert
        assert declared is True

    def test_the_sibling_rule_is_declared_warn(self):
        # Arrange
        table = RULE_SEVERITY
        # Act
        severity = table["§1u"]
        # Assert
        assert severity == "warn"

    def test_the_owning_rule_is_still_declared_error(self):
        """The downgrade must not have leaked onto §1 itself."""
        # Arrange
        table = RULE_SEVERITY
        # Act
        severity = table["§1"]
        # Assert
        assert severity == "error"


class TestACleanBridgeStaysClean:
    """The rule must not have become a rule that always fires."""

    def test_a_safe_mount_produces_no_finding_for_the_owner(self, findings):
        # Arrange
        source = SAFE_MOUNT
        # Act
        out = findings(BRIDGE_OWNER, source)
        # Assert
        assert out == []

    def test_a_safe_mount_produces_no_finding_for_a_bystander(self, findings):
        # Arrange
        source = SAFE_MOUNT
        # Act
        out = findings("scitex-io", source)
        # Assert
        assert out == []


    def test_a_tool_written_by_hand_is_right_when_there_is_no_server(self, findings):
        # Arrange
        source = HAND_WRAP
        # Act
        out = findings("scitex-io", source, resolve_mcp_server=_no_server)
        # Assert
        assert out == []


class TestAServerTheUmbrellaDoesNotFind:
    """The package can repair this one, so the finding names the package."""

    def test_the_finding_names_the_package(self, findings):
        # Arrange
        source = SAFE_MOUNT
        # Act
        out = findings("scitex-io", source, resolve_mcp_server=_server_out_of_sight)
        # Assert
        assert [v.command for v in out] == ["scitex-io"]

    def test_the_finding_does_not_fail_the_gate(self, findings):
        # Arrange
        source = SAFE_MOUNT
        # Act
        out = findings("scitex-io", source, resolve_mcp_server=_server_out_of_sight)
        # Assert
        assert max_severity(out) == "warn"

    def test_the_message_says_where_the_umbrella_looks(self, findings):
        # Arrange
        source = SAFE_MOUNT
        # Act
        out = findings("scitex-io", source, resolve_mcp_server=_server_out_of_sight)
        # Assert
        assert "scitex_io._mcp_server, scitex_io.mcp_server" in out[0].message


class TestAnUmbrellaThatCannotBeRead:
    """No umbrella to look at is not the same as a clean umbrella."""

    def test_the_reason_is_returned(self, tmp_path):
        # Arrange
        read = lambda: read_umbrella(tmp_path)  # noqa: E731
        # Act
        reason = _check_bridge_pattern("scitex-io", [], read_installed_umbrella=read)
        # Assert
        assert "has no `_mcp/__init__.py`" in reason

    def test_a_readable_umbrella_gives_no_reason(self, tmp_path):
        # Arrange
        (tmp_path / "_mcp").mkdir()
        (tmp_path / "_mcp" / "__init__.py").write_text(LOOP)
        # Act
        reason = _check_bridge_pattern(
            "scitex-io",
            [],
            read_installed_umbrella=lambda: read_umbrella(tmp_path),
            resolve_mcp_server=_server_everywhere,
        )
        # Assert
        assert reason is None


# EOF
