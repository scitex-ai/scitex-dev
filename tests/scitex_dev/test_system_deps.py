"""Tests for scitex_dev.system_deps (federated system-dependency aggregation).

Uses the real ``extra_providers`` injection seam (no mocks) to supply fake
providers, mirroring how discover_jobs is tested.
"""

from __future__ import annotations

import json
import os

import pytest
from click.testing import CliRunner

from scitex_dev._cli import main
from scitex_dev._cli.ecosystem._cmds._system_deps import (
    _do_install,
    _read_baseline,
    _superset_delta,
)
from scitex_dev.system_deps import SystemDepSpec, discover_system_deps


def test_discover_returns_specs_from_an_injected_provider():
    # Arrange
    def provide():
        return [SystemDepSpec("ffmpeg", "audio decode", "scitex-audio")]

    # Act
    packages = [d.package for d in discover_system_deps(include_entry_points=False, extra_providers=[provide])]
    # Assert
    assert packages == ["ffmpeg"]


def test_discover_dedups_by_package_first_provider_wins():
    # Arrange
    def first():
        return [SystemDepSpec("ffmpeg", "from-first", "scitex-audio")]

    def second():
        return [SystemDepSpec("ffmpeg", "from-second", "scitex-cv")]

    # Act
    deps = discover_system_deps(include_entry_points=False, extra_providers=[first, second])
    # Assert
    assert [(d.package, d.provider) for d in deps] == [("ffmpeg", "scitex-audio")]


def test_discover_sorts_by_package_name():
    # Arrange
    def provide():
        return [
            SystemDepSpec("portaudio19-dev", "mic capture", "scitex-audio"),
            SystemDepSpec("ffmpeg", "audio decode", "scitex-audio"),
        ]

    # Act
    packages = [d.package for d in discover_system_deps(include_entry_points=False, extra_providers=[provide])]
    # Assert
    assert packages == ["ffmpeg", "portaudio19-dev"]


def test_discover_skips_a_provider_that_raises():
    # Arrange
    def boom():
        raise RuntimeError("broken leaf provider")

    def ok():
        return [SystemDepSpec("biber", "bibliography", "scitex-writer")]

    # Act
    packages = [d.package for d in discover_system_deps(include_entry_points=False, extra_providers=[boom, ok])]
    # Assert
    assert packages == ["biber"]


def test_spec_rejects_empty_package():
    # Arrange
    empty_package = ""

    # Act
    def construct():
        return SystemDepSpec(empty_package, "purpose", "scitex-writer")

    # Assert
    with pytest.raises(ValueError):
        construct()


def test_spec_carries_optional_apt_repo():
    # Arrange
    spec = SystemDepSpec("apptainer", "containers", "sac", apt_repo="ppa:apptainer/ppa")
    # Act
    apt_repo = spec.apt_repo
    # Assert
    assert apt_repo == "ppa:apptainer/ppa"


def test_cli_system_deps_list_exits_zero():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "system-deps", "list"])
    # Assert
    assert result.exit_code == 0


def test_cli_system_deps_list_json_emits_an_array():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "system-deps", "list", "--json"])
    # Assert
        # result.stdout, NEVER result.output. From click 8.2 `output` is an
    # independent stream that MIXES stdout and stderr in write order, so any
    # library WARNING lands ahead of the payload and json.loads chokes on it.
    # Measured on the self-hosted runner 2026-08-13: the editable-drift check
    # printed "WARN: editable scitex-dev: HEAD is 1 commit(s) behind its
    # remote" to stderr, and it took the v0.49.1 release red on py3.12 while
    # 3.11 and 3.13 passed — the difference was only which checkout the runner
    # happened to have. The drift line is CORRECT and correctly on stderr;
    # asserting on the merged stream is what was wrong.
    assert result.stdout.strip().startswith("[")


def test_cli_system_deps_default_table_exits_zero():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "system-deps"])
    # Assert
    assert result.exit_code == 0


def test_cli_system_deps_install_defaults_to_dry_run_exits_zero():
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(main, ["ecosystem", "system-deps", "install"])
    # Assert
    assert result.exit_code == 0


@pytest.mark.skipif(
    not getattr(os, "geteuid", lambda: 0)(), reason="Never run an APT install as root"
)
def test_cli_system_deps_install_propagates_nonroot_refusal():
    # Arrange
    runner = CliRunner()

    # Act
    result = runner.invoke(
        main,
        ["ecosystem", "system-deps", "install", "--provider", "scitex-dev", "--yes"],
    )

    # Assert
    assert (result.exit_code, "install --yes needs root" in result.stderr) == (1, True)


def test_do_install_dry_run_previews_without_running():
    # Arrange
    deps = [SystemDepSpec("ffmpeg", "decode", "scitex-audio", apt_repo="ppa:x/y")]
    # Act
    rc = _do_install(deps, dry_run=True)
    # Assert
    assert rc == 0


def test_superset_delta_flags_a_missing_baseline_package():
    # Arrange
    aggregated = {"ffmpeg"}
    baseline = {"ffmpeg", "biber"}
    # Act
    missing, _added = _superset_delta(aggregated, baseline)
    # Assert
    assert missing == ["biber"]


def test_superset_delta_reports_packages_added_by_providers():
    # Arrange
    aggregated = {"ffmpeg", "biber"}
    baseline = {"ffmpeg"}
    # Act
    _missing, added = _superset_delta(aggregated, baseline)
    # Assert
    assert added == ["biber"]


def test_read_baseline_skips_comments_and_blank_lines(tmp_path):
    # Arrange
    baseline_file = tmp_path / "recipe-apt.txt"
    baseline_file.write_text("ffmpeg\n\n# a comment\nbiber  # inline\n")
    # Act
    names = _read_baseline(str(baseline_file))
    # Assert
    assert names == {"ffmpeg", "biber"}


def test_cli_validate_superset_is_green_on_an_empty_baseline(tmp_path):
    # Arrange
    baseline_file = tmp_path / "empty.txt"
    baseline_file.write_text("# nothing required\n")
    # Act
    result = CliRunner().invoke(
        main,
        ["ecosystem", "system-deps", "validate-superset", "--baseline", str(baseline_file)],
    )
    # Assert
    assert result.exit_code == 0


def test_cli_validate_superset_is_red_on_an_undeclared_package(tmp_path):
    # Arrange
    baseline_file = tmp_path / "recipe.txt"
    baseline_file.write_text("zzz-not-a-declared-apt-pkg\n")
    # Act
    result = CliRunner().invoke(
        main,
        ["ecosystem", "system-deps", "validate-superset", "--baseline", str(baseline_file)],
    )
    # Assert
    assert result.exit_code == 1


def test_cli_validate_superset_json_reports_a_red_verdict(tmp_path):
    # Arrange
    baseline_file = tmp_path / "recipe.txt"
    baseline_file.write_text("zzz-not-a-declared-apt-pkg\n")
    # Act
    result = CliRunner().invoke(
        main,
        [
            "ecosystem",
            "system-deps",
            "validate-superset",
            "--baseline",
            str(baseline_file),
            "--json",
        ],
    )
    # Assert
    assert json.loads(result.stdout)["verdict"] == "red"


def _hermes_spec():
    # Arrange helper: one script-kind dep shaped like the Hermes installer
    # declaration (pinned https URL, non-interactive args, verify command).
    return SystemDepSpec(
        "hermes-agent",
        "fleet hosts run the Hermes harness resident",
        "scitex-agent-container",
        kind="script",
        install_url="https://hermes-agent.nousresearch.com/install.sh",
        install_args=("--skip-setup", "--non-interactive"),
        verify_command="hermes --version",
    )


def test_spec_defaults_to_apt_kind():
    # Arrange
    spec = SystemDepSpec("ffmpeg", "audio decode", "scitex-audio")
    # Act
    kind = spec.kind
    # Assert — every pre-extension declaration behaves exactly as before.
    assert kind == "apt"


def test_spec_rejects_an_unknown_kind():
    # Arrange
    unknown = "brew"

    # Act
    def construct():
        return SystemDepSpec("tool", "purpose", "leaf", kind=unknown)

    # Assert
    with pytest.raises(ValueError):
        construct()


def test_script_spec_requires_an_https_install_url():
    # Arrange
    plain_http = "http://example.com/install.sh"

    # Act
    def construct():
        return SystemDepSpec(
            "tool", "purpose", "leaf", kind="script", install_url=plain_http
        )

    # Assert — a fleet-wide install must not be downgradeable on the wire.
    with pytest.raises(ValueError):
        construct()


def test_script_spec_requires_an_install_url():
    # Arrange
    # Act
    def construct():
        return SystemDepSpec("tool", "purpose", "leaf", kind="script")

    # Assert
    with pytest.raises(ValueError):
        construct()


def test_apt_spec_must_not_carry_an_install_url():
    # Arrange
    # Act
    def construct():
        return SystemDepSpec(
            "ffmpeg",
            "audio decode",
            "scitex-audio",
            install_url="https://example.com/install.sh",
        )

    # Assert — kinds do not mix; a URL means kind="script".
    with pytest.raises(ValueError):
        construct()


def test_discover_aggregates_a_script_kind_dep():
    # Arrange
    def provide():
        return [_hermes_spec()]

    # Act
    deps = discover_system_deps(
        include_entry_points=False, extra_providers=[provide]
    )
    # Assert — one group carries both kinds.
    assert [(d.package, d.kind) for d in deps] == [("hermes-agent", "script")]


@pytest.fixture()
def _system_deps_list_probe():
    # Arrange
    runner = CliRunner()
    # Act — --json shares the code path; the real (installed) provider set
    # has no script-kind deps yet, but the filter is what the tests pin.
    return runner.invoke(main, ["ecosystem", "system-deps", "list", "--json"])


def test_cli_system_deps_list_json_exits_zero(_system_deps_list_probe):
    # Arrange — probe runs the shared code path once (see fixture).
    # Act — see fixture.
    # Assert
    assert _system_deps_list_probe.exit_code == 0


def test_cli_system_deps_list_stays_apt_only(_system_deps_list_probe):
    # Arrange — probe runs the shared code path once (see fixture).
    # Act — see fixture.
    # Assert
    assert all(d["kind"] == "apt" for d in json.loads(_system_deps_list_probe.stdout))


def test_cli_install_script_previews_without_running():
    # Arrange
    runner = CliRunner()
    # Act — dry-run is the default; no installer runs.
    result = runner.invoke(main, ["ecosystem", "system-deps", "install-script"])
    # Assert
    assert result.exit_code == 0


def test_do_install_script_dry_run_previews_the_pinned_command():
    # Arrange
    from scitex_dev._cli.ecosystem._cmds._system_deps import _do_install_script

    # Act
    rc = _do_install_script([_hermes_spec()], dry_run=True)
    # Assert
    assert rc == 0


def test_do_install_refuses_a_script_kind_dep():
    # Arrange — a direct caller passing a mixed set must fail loud, never
    # silently apt-install a tool name.
    from scitex_dev._cli.ecosystem._cmds._system_deps import _do_install

    # Act
    rc = _do_install([_hermes_spec()], dry_run=True)
    # Assert
    assert rc == 1
