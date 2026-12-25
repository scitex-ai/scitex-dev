#!/usr/bin/env python3
"""Tests for scitex_dev._cli.audit._summary._mcp_audit — MCP-side helpers."""

from __future__ import annotations

import pytest

from scitex_dev._cli.audit._summary._audit import Violation
from scitex_dev._cli.audit._summary._mcp_audit import (
    _check_skills_pair,
    _check_tool_naming,
    _import_name,
    _short_name,
)


class TestNameDerivation:
    def test_import_name_replaces_hyphen(self):
        # Arrange
        # Act
        # Assert
        assert _import_name("scitex-cloud") == "scitex_cloud"

    def test_short_name_strips_scitex_prefix(self):
        # Arrange
        # Act
        # Assert
        assert _short_name("scitex-cloud") == "cloud"

    def test_short_name_keeps_umbrella_name_unchanged(self):
        # Arrange
        # Act
        # Assert
        assert _short_name("scitex") == "scitex"

    def test_short_name_compound_uses_underscore_short_name_scitex_orochi_mcp_orochi_mcp(
        self,
    ):
        # Compound names must produce a valid Python identifier suffix
        # so they can serve as both tool prefix and bridge-file basename.
        # Arrange
        # Act
        # Assert
        assert _short_name("scitex-orochi-mcp") == "orochi_mcp"

    def test_short_name_compound_uses_underscore_short_name_scitex_cloud_mcp_cloud_mcp(
        self,
    ):
        # Compound names must produce a valid Python identifier suffix
        # so they can serve as both tool prefix and bridge-file basename.
        # Arrange
        # Act
        # Assert
        assert _short_name("scitex-cloud-mcp") == "cloud_mcp"


class TestSkipNonStandalone:
    def test_umbrella_package_is_skipped(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _should_skip

        assert _should_skip("scitex") is True

    def test_mcp_server_packages_skipped_should_skip_scitex_cloud_mcp_is_true(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _should_skip

        assert _should_skip("scitex-cloud-mcp") is True

    def test_mcp_server_packages_skipped_should_skip_scitex_orochi_server_is_true(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _should_skip

        assert _should_skip("scitex-orochi-server") is True

    def test_normal_package_not_skipped_should_skip_scitex_cloud_is_false(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _should_skip

        assert _should_skip("scitex-cloud") is False

    def test_normal_package_not_skipped_should_skip_scitex_stats_is_false(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _should_skip

        assert _should_skip("scitex-stats") is False

    def test_audit_one_returns_skip_status_status_skip_not_standalone(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _audit_one_mcp

        status, violations = _audit_one_mcp("scitex")
        assert status == "skip-not-standalone"

    def test_audit_one_returns_skip_status_violations(self):
        # Arrange
        # Act
        # Assert
        from scitex_dev._cli.audit._summary._mcp_audit import _audit_one_mcp

        status, violations = _audit_one_mcp("scitex")
        assert violations == []


class TestToolNamingOK:
    def test_canonical_verb_noun_passes(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-cloud", ["cloud_repo_clone"], out)
        assert out == []

    def test_bare_verb_with_object_in_params(self):
        # `io_save` — bare verb is fine; save takes the object via a param.
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-io", ["io_save"], out)
        assert out == []

    def test_bare_verb_audio_speak_is_accepted(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-audio", ["audio_speak"], out)
        assert out == []


class TestToolNamingFlagged:
    def test_double_prefix_in_tool_name_is_flagged(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-dev", ["dev_dev_bulk_rename"], out)
        rules = [v.rule for v in out]
        assert "§1" in rules

    def test_ls_synonym_for_list_is_flagged(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-io", ["io_ls_files"], out)
        assert any(v.rule == "§2" and "synonym" in v.message for v in out)

    def test_double_underscore_typo_is_flagged(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-io", ["io__save"], out)
        # Either §2 typo or naming violation — message should mention `__`
        assert any("__" in v.message for v in out)

    def test_bare_verb_list_needs_noun_object(self):
        # `cloud_list` — bare `list` needs a noun.
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-cloud", ["cloud_list"], out)
        assert any(v.rule == "§2" and "needs" in v.message for v in out)

    def test_uppercase_tool_name_rejected_as_non_snake(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_tool_naming("scitex-io", ["io_SaveFile"], out)
        assert any("snake_case" in v.message for v in out)


class TestSkillsPair:
    def test_both_skills_present_yields_no_violations(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair(
            "scitex-cloud", {"cloud_skills_list", "cloud_skills_get"}, out
        )
        assert out == []

    def test_present_under_convention_a_bare(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair("scitex-cloud", {"skills_list", "skills_get"}, out)
        assert out == []

    def test_missing_both_skills_emits_two_violations_len_out_2(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair("scitex-cloud", {"repo_clone"}, out)
        assert len(out) == 2

    def test_missing_both_skills_emits_two_violations_all_v_rule_5_for_v_in_out(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair("scitex-cloud", {"repo_clone"}, out)
        assert all(v.rule == "§5" for v in out)

    def test_missing_one_skill_emits_single_violation_len_out_1(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair("scitex-cloud", {"cloud_skills_list"}, out)
        assert len(out) == 1

    def test_missing_one_skill_emits_single_violation_skills_get_in_out_0_message(self):
        # Arrange
        # Act
        # Assert
        out: list[Violation] = []
        _check_skills_pair("scitex-cloud", {"cloud_skills_list"}, out)
        assert "skills_get" in out[0].message


#: Audit an installed package next to an umbrella that registers nothing.
AUDIT_IN_A_PROCESS = (
    "from scitex_dev._cli.audit._summary._mcp_audit import _audit_one_mcp\n"
    "found = []\n"
    "_audit_one_mcp('scitex-discovery-fixture', not_checked=found)\n"
    "print(found)\n"
)


class TestPartsThatWereNotChecked:
    """The audit says so when it could not look."""

    def test_an_umbrella_that_cannot_be_read_is_named(self, tmp_path):
        # Arrange
        import subprocess
        import sys

        files = {
            "scitex/__init__.py": "",
            "scitex_discovery_fixture/__init__.py": "",
            "scitex_discovery_fixture/_mcp_server.py": (
                "from fastmcp import FastMCP\nmcp = FastMCP('fixture')\n"
            ),
        }
        for name, content in files.items():
            (tmp_path / name).parent.mkdir(exist_ok=True)
            (tmp_path / name).write_text(content)
        # Act
        result = subprocess.run(
            [sys.executable, "-c", AUDIT_IN_A_PROCESS],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=240,
        )
        # Assert
        assert "§1 mount by the umbrella: the installed `scitex` has no" in (
            result.stdout
        ), result.stderr

    @pytest.fixture
    def not_checked(self, tmp_path):
        """What the audit of a package with these modules could not check."""
        import subprocess
        import sys

        def audit(modules: dict[str, str]) -> str:
            package = tmp_path / "scitex_discovery_fixture"
            package.mkdir()
            for name, content in {"__init__.py": "", **modules}.items():
                (package / name).write_text(content)
            done = subprocess.run(
                [sys.executable, "-c", AUDIT_IN_A_PROCESS],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=240,
            )
            return done.stdout.strip() or done.stderr

        return audit

    @pytest.mark.parametrize(
        ("source", "error"),
        [
            (
                "from scitex_discovery_fixture._gone import x\n",
                "ModuleNotFoundError: No module named 'scitex_discovery_fixture._gone'",
            ),
            ("import no_such_package\n", "No module named 'no_such_package'"),
            ("raise SystemExit('settings missing')\n", "SystemExit: settings missing"),
            (
                "def __getattr__(name):\n    raise ImportError('needs the extra')\n",
                "ImportError: needs the extra",
            ),
        ],
    )
    def test_a_server_module_that_does_not_load_is_named(
        self, not_checked, source, error
    ):
        # Arrange
        modules = {"_server.py": source}
        # Act
        said = not_checked(modules)
        # Assert
        assert ("`scitex_discovery_fixture._server` (" in said, error in said) == (
            True,
            True,
        ), said

    def test_a_package_without_a_server_module_has_nothing_unchecked(self, not_checked):
        # Arrange
        modules = {"_mcp.py": "", "other.py": "import no_such_package\n"}
        # Act
        said = not_checked(modules)
        # Assert
        assert said == "[]"

    def test_a_missing_sdk_is_named(self):
        # Arrange
        from scitex_dev._cli.audit._summary._mcp_bridge import missing_sdk

        # Act
        reason = missing_sdk("an_sdk_that_is_not_installed")
        # Assert
        assert "`an_sdk_that_is_not_installed` is not installed here" in reason

    def test_the_json_record_has_the_parts_not_checked(self, capfd):
        # Arrange
        import json

        from scitex_dev._cli.audit._summary._mcp_audit import run_audit_mcp

        # Act
        run_audit_mcp("scitex-dev", output_json=True)
        # Assert
        assert "not_checked" in json.loads(capfd.readouterr().out)["results"][0]


@pytest.fixture(scope="module")
def audited():
    from scitex_dev._cli.audit._summary._mcp_audit import _audit_one_mcp

    return _audit_one_mcp("scitex-dev")


class TestTheServerOfScitexDevItself:
    """It is in `_mcp._server`, where the audit looks since 2026-12-25."""

    def test_the_server_is_found(self, audited):
        # Arrange
        # Act
        status, _ = audited
        # Assert
        assert status != "no-mcp-server"

    def test_no_finding_is_an_error(self, audited):
        # Arrange
        from scitex_dev._cli.audit._summary._severity import severity_of

        # Act
        errors = [v for v in audited[1] if severity_of(v) == "error"]
        # Assert
        assert errors == []

    def test_a_parity_finding_says_what_to_do_and_when_it_is_done(self, audited):
        # Arrange
        parity = [v.message for v in audited[1] if v.rule == "§6w"]
        # Act
        complete = [
            "To do: " in text and "Done when `scitex-dev ecosystem" in text
            for text in parity
        ]
        # Assert
        assert complete == [True, True]


class TestAServerInARecentPlace:
    """Errors become warnings there, and only there."""

    @pytest.fixture
    def run(self, tmp_path):
        import subprocess
        import sys

        def audit(module: str) -> str:
            package = tmp_path / "scitex_recent_fixture"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / f"{module}.py").write_text(
                "from fastmcp import FastMCP\nmcp = FastMCP('fixture')\n"
            )
            done = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from scitex_dev._cli.audit._summary._mcp_audit import "
                    "_audit_one_mcp as audit\n"
                    "found = audit('scitex-recent-fixture')[1]\n"
                    "print(sorted({v.rule for v in found} - {'§1u'}))\n",
                ],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=240,
            )
            return done.stdout.strip() or done.stderr

        return audit

    def test_missing_skill_tools_are_a_warning(self, run):
        # Arrange
        module = "_server"
        # Act
        rules = run(module)
        # Assert
        assert rules == "['§5w']"

    def test_missing_skill_tools_stay_an_error_in_the_first_places(self, run):
        # Arrange
        module = "_mcp_server"
        # Act
        rules = run(module)
        # Assert
        assert rules == "['§5']"


class TestRequiredMcpSubcommands:
    def test_the_audit_asks_for_install_not_for_its_retired_name(self):
        # Arrange
        from scitex_dev._cli.audit._summary._mcp_audit import (
            REQUIRED_MCP_SUBCOMMANDS as names,
        )

        # Act
        found = ("install" in names, "show-installation" in names)
        # Assert
        assert found == (True, False)

    def test_scitex_dev_itself_has_every_required_subcommand(self):
        # Arrange
        from scitex_dev._cli import main
        from scitex_dev._cli.audit._summary._mcp_audit import REQUIRED_MCP_SUBCOMMANDS

        # Act
        commands = main.commands["mcp"].commands
        # Assert
        assert [
            n for n in REQUIRED_MCP_SUBCOMMANDS if n not in commands or commands[n].hidden
        ] == []


class TestListTools:
    """`_list_tools` must work on FastMCP 2.x (get_tools dict) and 3.x (list).

    Regression guard: it previously called `mcp.list_tools()` directly, which
    raised `AttributeError` on FastMCP 2.x. It now routes through the
    `get_tools_sync` version-bridge shim.
    """

    @staticmethod
    def _server():
        FastMCP = pytest.importorskip("fastmcp").FastMCP
        mcp = FastMCP("test-server")

        @mcp.tool()
        def cloud_repo_clone(url: str) -> str:
            """Clone a repo."""
            return url

        return mcp

    def test_list_tools_on_fastmcp_server_returns_a_list(self):
        # Arrange
        from scitex_dev._cli.audit._summary._mcp_audit import _list_tools

        # Act
        tools = _list_tools(self._server())
        # Assert
        assert isinstance(tools, list)

    def test_list_tools_includes_registered_tool_by_name(self):
        # Arrange
        from scitex_dev._cli.audit._summary._mcp_audit import _list_tools

        # Act
        names = [getattr(t, "name", "") for t in _list_tools(self._server())]
        # Assert
        assert "cloud_repo_clone" in names
