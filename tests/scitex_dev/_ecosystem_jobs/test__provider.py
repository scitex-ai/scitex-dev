"""The ecosystem-jobs provider roster.

Pins the operator-mandated ecosystem self-pull: a central timer that keeps
every managed checkout's develop current via the non-destructive
``ecosystem sync`` sweep.
"""

from __future__ import annotations

import subprocess

import pytest

from scitex_dev._ecosystem_jobs._provider import (
    JOB_SHELL_BODIES,
    log_path_for,
    provide_jobs,
)
from scitex_dev._supervisor._schedule import cadence_sec, unschedulable

LOCAL_HYGIENE = "scitex-dev-branch-hygiene"
REMOTE_HYGIENE = "scitex-dev-branch-hygiene-remote"
ONE_DAY_SEC = 86400.0


def test_provider_registers_the_self_pull_timer():
    """The self-pull job is registered as a systemd timer (boot + periodic)."""
    # Arrange
    timer_names = {job.name for job in provide_jobs() if job.kind == "timer"}
    # Act
    registered = "scitex-dev-ecosystem-self-pull" in timer_names
    # Assert
    assert registered


def test_self_pull_command_is_the_bare_exec_verb():
    """The verb owns logging (#367), so command is the bare `cron exec` line."""
    # Arrange
    by_name = {job.name: job for job in provide_jobs()}
    # Act
    command = by_name["scitex-dev-ecosystem-self-pull"].command
    # Assert
    assert command == "scitex-dev ecosystem cron exec scitex-dev-ecosystem-self-pull"


def test_self_pull_body_runs_the_ff_only_sync_sweep():
    """The pure shell body drives the existing ff-only `ecosystem sync`."""
    # Arrange
    # Act
    body = JOB_SHELL_BODIES["scitex-dev-ecosystem-self-pull"]
    # Assert
    assert "ecosystem sync --yes" in body


def test_self_pull_logs_under_runtime_logs():
    """The job's log resolves under `runtime/logs/`, never `dev/logs/`."""
    # Arrange
    # Act
    log = log_path_for("scitex-dev-ecosystem-self-pull").as_posix()
    # Assert
    assert log.endswith(".scitex/dev/runtime/logs/timer-ecosystem-self-pull.log")


def test_provider_registers_the_drift_report_timer():
    """The unified drift observer is registered as a periodic timer."""
    # Arrange
    timer_names = {job.name for job in provide_jobs() if job.kind == "timer"}
    # Act
    registered = "scitex-dev-drift-report" in timer_names
    # Assert
    assert registered


def test_drift_report_body_runs_the_ecosystem_drift_report():
    """The pure shell body drives the read-only `ecosystem drift-report`."""
    # Arrange
    # Act
    body = JOB_SHELL_BODIES["scitex-dev-drift-report"]
    # Assert
    assert "ecosystem drift-report" in body


def test_drift_report_command_is_the_bare_exec_verb():
    """The timer's ExecStart is the bare `cron exec` line (verb owns logging)."""
    # Arrange
    by_name = {job.name: job for job in provide_jobs()}
    # Act
    command = by_name["scitex-dev-drift-report"].command
    # Assert
    assert command == "scitex-dev ecosystem cron exec scitex-dev-drift-report"


def test_drift_report_timer_cadence_is_conservative_six_hours():
    """Schedule stays conservative (6h) per the spec — not a PyPI-thrash loop."""
    # Arrange
    by_name = {job.name: job for job in provide_jobs()}
    # Act
    cadence = by_name["scitex-dev-drift-report"].on_unit_active_sec
    # Assert
    assert cadence == "6h"


def test_provider_registers_the_freshness_gc_cron():
    """The organization freshness orchestrator is registered daily."""
    # Arrange
    cron_names = {job.name for job in provide_jobs() if job.kind == "cron"}
    # Act
    registered = "scitex-dev-freshness-gc" in cron_names
    # Assert
    assert registered


def test_freshness_gc_body_ships_in_dry_run_mode():
    """SAFETY: the scheduled job runs in --dry-run — no auto-mass-close."""
    # Arrange
    # Act
    body = JOB_SHELL_BODIES["scitex-dev-freshness-gc"]
    # Assert
    assert "--dry-run" in body


def test_freshness_gc_body_does_not_apply():
    """SAFETY: the scheduled job must NOT pass --apply on first fire."""
    # Arrange
    # Act
    body = JOB_SHELL_BODIES["scitex-dev-freshness-gc"]
    # Assert
    assert "--apply" not in body


def test_freshness_gc_body_runs_the_organization_orchestrator():
    """The cron drives the one GitHub + Cards cutoff orchestrator."""
    # Arrange
    # Act
    body = JOB_SHELL_BODIES["scitex-dev-freshness-gc"]
    # Assert
    assert "ecosystem apply-freshness-gc --dry-run --json" in body


def test_freshness_gc_body_does_not_suppress_integration_failures():
    """A requested-but-unavailable Cards integration must fail the job loud."""
    # Arrange
    body = JOB_SHELL_BODIES["scitex-dev-freshness-gc"]
    # Act
    suppresses_failure = "|| true" in body
    # Assert
    assert suppresses_failure is False


# --------------------------------------------------------------------------- #
# venv-refresh must reach EVERY package venv, and must be able to fail         #
# --------------------------------------------------------------------------- #
#
# Operator rule, 2026-08-19, stated as global: "cd ~/proj/xxx && source
# .venv/bin/activate && uv pip install -Ue .[all] must be done periodically;
# especially when the package updated ... in any place in any host", and
# "they must have self-update system turned on ... especially for the ones
# with EDITABLE installation".
#
# The job previously passed `--venv current` for every pass, which refreshes
# only the interpreter the job happens to run under. Measured on
# ywata-note-win: three green runs in one day while the operator's own venv
# sat 6 minor versions behind and needed 56 packages moved by hand.


def _venv_refresh_body() -> str:
    from scitex_dev._ecosystem_jobs._provider import JOB_SHELL_BODIES

    return JOB_SHELL_BODIES["scitex-dev-venv-refresh"]


def test_venv_refresh_targets_every_package_venv():
    # Arrange — `per-package` is `ecosystem install`'s DEFAULT and creates or
    # refreshes ~/proj/<pkg>/.venv for every package. Asserting on the flag
    # rather than on "not current" because the flag is the thing that reaches
    # the other venvs; a body with neither flag would silently inherit the
    # default and pass a negative assertion.
    # Act
    body = _venv_refresh_body()
    # Assert
    assert "--venv per-package" in body


def test_venv_refresh_still_refreshes_the_shared_runtime_venv():
    # Arrange — agents EXECUTE from the shared venv, so dropping `current`
    # entirely would fix the operator's venv and break the fleet's. Both
    # populations are refreshed; this test exists so a future simplification
    # that deletes one notices it is deleting a population.
    # Act
    body = _venv_refresh_body()
    # Assert
    assert "--venv current" in body


def test_venv_refresh_cannot_swallow_a_failed_install():
    # Arrange — THE LOAD-BEARING ONE. With `|| true` the unit reported success
    # three times while installing into a venv nobody uses. An observe job may
    # use `|| true` (a drift FINDING is data, not a unit failure); this job
    # INSTALLS, and a failed install is a failure.
    # Act
    body = _venv_refresh_body()
    # Assert
    assert "|| true" not in body


def test_venv_refresh_stops_at_the_first_failing_pass():
    # Arrange — three passes chained with `;` would run passes 2 and 3 after
    # pass 1 died, and the exit code would be pass 3's. `set -e` makes the
    # first failure the job's failure.
    # Act
    body = _venv_refresh_body()
    # Assert
    assert body.startswith("set -e; ")


def test_venv_refresh_upgrades_dependencies_not_only_the_package():
    # Arrange — an EDITABLE install tracks a moving checkout, so the package
    # is current by construction while its DEPENDENCIES rot. That gap is what
    # the operator hit: 56 packages moved by a manual `uv pip install -Ue`.
    # Act
    body = _venv_refresh_body()
    # Assert
    assert "--upgrade" in body and "--extras all" in body


# ------------------------------------------------------------------ #
# BRANCH HYGIENE — SCHEDULED, not merely declared.                    #
#                                                                     #
# A JobSpec the supervisor cannot place is invisible: it never runs,  #
# and "it never ran" looks exactly like "it was never scheduled". So  #
# these ask the SCHEDULER, not the declaration.                       #
#                                                                     #
# The distinction is not academic. `_supervisor._schedule.cadence_sec`#
# reads `on_unit_active_sec` and `schedule` and does NOT read         #
# `on_calendar` — so a timer-kind job declaring only a wall-clock     #
# anchor passes `JobSpec.validate()`, appears in every listing, and   #
# has no cadence at all. Eight timers on one host have never fired.   #
# ------------------------------------------------------------------ #


def _hygiene(name: str):
    return next(job for job in provide_jobs() if job.name == name)


def test_the_branch_hygiene_local_leg_is_declared():
    # Arrange
    names = {job.name for job in provide_jobs()}
    # Act
    declared = LOCAL_HYGIENE in names
    # Assert
    assert declared


def test_the_branch_hygiene_local_leg_runs_daily_on_the_supervisors_clock():
    # Arrange — the measurement that separates scheduled from declared.
    spec = _hygiene(LOCAL_HYGIENE)
    # Act
    cadence = cadence_sec(spec)
    # Assert
    assert cadence == ONE_DAY_SEC


def test_the_branch_hygiene_remote_leg_runs_daily_on_the_supervisors_clock():
    # Arrange
    spec = _hygiene(REMOTE_HYGIENE)
    # Act
    cadence = cadence_sec(spec)
    # Assert
    assert cadence == ONE_DAY_SEC


def test_no_declared_job_is_unschedulable():
    # Arrange — the scheduler's own report over the whole roster, so a job
    # added later with an unreadable cadence fails HERE rather than in a log
    # nobody reads.
    specs = provide_jobs()
    # Act
    orphans = unschedulable(specs)
    # Assert
    assert orphans == []


def test_branch_hygiene_ships_without_execute():
    # Arrange — constitution §2. A measured single manual pass was 251 local
    # + 155 remote deletions on ONE host; an unattended first fire must not
    # do that across seven. Flip by adding ` --execute` after a human has
    # read a fleet-wide dry run.
    body = JOB_SHELL_BODIES[LOCAL_HYGIENE]
    # Act
    arms_it = "--execute" in body
    # Assert
    assert not arms_it


def test_branch_hygiene_remote_ships_without_execute():
    # Arrange — the same rule, on the leg with no local bundle to undo it.
    body = JOB_SHELL_BODIES[REMOTE_HYGIENE]
    # Act
    arms_it = "--execute" in body
    # Assert
    assert not arms_it


def test_branch_hygiene_local_leg_never_touches_the_remote():
    # Arrange — otherwise every host races every other host on shared refs.
    body = JOB_SHELL_BODIES[LOCAL_HYGIENE]
    # Act
    scoped = "--no-remote" in body
    # Assert
    assert scoped


def test_branch_hygiene_remote_leg_does_not_also_sweep_local_branches():
    # Arrange — otherwise the control-plane host sweeps its checkouts twice.
    body = JOB_SHELL_BODIES[REMOTE_HYGIENE]
    # Act
    scoped = "--no-local" in body
    # Assert
    assert scoped


def test_apps_delivery_observer_declares_bounded_timer():
    # Arrange
    specs = provide_jobs()
    # Act
    job = next(j for j in specs if j.name == "scitex-dev-apps-delivery-observe")
    # Assert
    assert (
        job.kind, job.schedule, job.command, job.on_boot_sec,
        cadence_sec(job), job.timeout_sec,
    ) == (
        "timer", "", "scitex-dev ecosystem cron exec scitex-dev-apps-delivery-observe",
        "5min", 300.0, 20,
    )


def test_apps_delivery_observer_uses_existing_runtime_log_sink():
    # Arrange
    name = "scitex-dev-apps-delivery-observe"
    # Act
    path = log_path_for(name)
    # Assert
    assert (
        path.as_posix().endswith(".scitex/dev/runtime/logs/timer-apps-delivery-observe.log"),
        name in JOB_SHELL_BODIES,
    ) == (True, False)


# --- scitex-dev-pypi-publication-audit -------------------------------------

JOB = "scitex-dev-pypi-publication-audit"
COMMAND = "scitex-dev ecosystem audit-pypi-publication --write-cards --notify"


def _spec():
    return next(j for j in provide_jobs() if j.name == JOB)


def test_job_is_a_timer_that_runs_every_quarter_of_an_hour():
    # Arrange
    spec = _spec()
    # Act
    cadence = (spec.kind, spec.on_unit_active_sec)
    # Assert
    assert cadence == ("timer", "15min")


def test_job_reads_its_host_environment_file():
    # Arrange
    spec = _spec()
    # Act
    env_file = spec.environment_file
    # Assert
    assert env_file == "%h/.scitex/dev/pypi-publication-audit.env"


def test_job_writes_cards_and_mails_for_real():
    # Arrange
    body = JOB_SHELL_BODIES[JOB]
    # Act
    live = COMMAND in body and "--dry-run" not in body
    # Assert
    assert live


@pytest.mark.parametrize(("rc", "unit_ok"), [(0, True), (1, True), (2, False)])
def test_job_treats_findings_as_success_and_failures_as_failure(rc, unit_ok):
    # Arrange
    body = JOB_SHELL_BODIES[JOB].replace(COMMAND, f"(exit {rc})")
    # Act
    returncode = subprocess.run(["bash", "-c", body], capture_output=True, check=False).returncode
    # Assert
    assert (returncode == 0) is unit_ok
