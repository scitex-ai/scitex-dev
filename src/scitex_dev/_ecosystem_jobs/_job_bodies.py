#!/usr/bin/env python3
"""Log targets and shell bodies of the jobs in :mod:`._provider`."""

from __future__ import annotations

# ---------------------------------------------------------------------------
# The federated cron/timer VERB owns logging, exactly as the built-in
# ``scitex-dev cron exec`` does since #367 (see ``jobs/_respawn.py``:25-27
# for the operator directive). Every job below reduces to the bare verb
# ``scitex-dev ecosystem cron exec <name>``; the ``cron exec`` dispatcher
# in ``_cli.ecosystem._cmds._jobs_cron`` wraps the body in
# ``jobs._logsink.redirect_to_log`` so mkdir + rotation + the fd-level
# (``os.dup2``) redirect all live in ONE place and land under
#
#     $HOME/.scitex/<package>/runtime/logs/<slug>.log
#
# never ``$HOME/.scitex/dev/logs/`` (the pre-#367 location this file used,
# which violated the directive). Routing timers through the verb also FIXES
# a latent bug: a systemd ``ExecStart`` is exec'd, not shell-parsed, so the
# old inline ``mkdir …; cmd >> log 2>&1`` string was mangled by
# ``resolve_execstart``'s ``shlex.split`` (junk args to ``/bin/mkdir``). A
# single console-script invocation resolves cleanly.
#
# ``JOB_LOG_TARGETS`` maps each job to ``(package, slug)``; the slug keeps
# the pre-existing log basename so operator greps / dashboards keep working.
JOB_LOG_TARGETS: dict[str, tuple[str, str]] = {
    "scitex-dev-pr-queue-retire": ("dev", "timer-pr-queue-retire"),
    "scitex-dev-apps-delivery-observe": ("dev", "timer-apps-delivery-observe"),
    "scitex-dev-deploy-freshness": ("dev", "cron-deploy-freshness"),
    "scitex-dev-freshness-gc": ("dev", "cron-freshness-gc"),
    "scitex-dev-ecosystem-self-pull": ("dev", "timer-ecosystem-self-pull"),
    "scitex-dev-drift-report": ("dev", "timer-drift-report"),
    "scitex-dev-local-state-audit": ("dev", "timer-local-state-audit"),
    "scitex-dev-host-config-check": ("dev", "timer-host-config-check"),
    "scitex-dev-venv-refresh": ("dev", "timer-venv-refresh"),
    "scitex-dev-branch-hygiene": ("dev", "cron-branch-hygiene"),
    "scitex-dev-branch-hygiene-remote": ("dev", "cron-branch-hygiene-remote"),
    "scitex-dev-pypi-publication-audit": ("dev", "timer-pypi-publication-audit"),
    "scitex-dev-release-tests": ("dev", "cron-release-tests"),
    "scitex-dev-skills-drift": ("dev", "timer-skills-drift"),
    "scitex-dev-skills-sync": ("dev", "cron-skills-sync"),
}

#: Pure shell bodies for the jobs whose body is not a Python entry point —
#: no mkdir, no redirect, no rotation; ``cron exec`` supplies all three via
#: the shared log sink (mirrors ``_cli.cron._job_commands.JOB_SHELL_BODIES``).
#: ``deploy-freshness`` is absent — it dispatches to ``_deploy_freshness.
#: run_once`` in Python, not a shell body. The ``|| true`` on the OBSERVE
#: jobs keeps a drift FINDING from marking the unit failed (drift is data
#: recorded in the log, not a unit failure — skill §4).
JOB_SHELL_BODIES: dict[str, str] = {
    "scitex-dev-freshness-gc": (
        "date -u +'== freshness-gc %Y-%m-%dT%H:%MZ =='; "
        # flip to --apply after fleet-wide dry-run validation — constitution
        # §2, do not auto-mass-close the organization on first fire.
        "scitex-dev ecosystem apply-freshness-gc --dry-run --json"
    ),
    "scitex-dev-ecosystem-self-pull": "scitex-dev ecosystem sync --yes",
    "scitex-dev-drift-report": (
        "date -u +'== drift-report %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem drift-report || true"
    ),
    "scitex-dev-local-state-audit": (
        "date -u +'== local-state-audit %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem audit-local-state || true"
    ),
    # The shared dev venv, kept current. `--venv current` means "the
    # interpreter this job runs under", so the unit's ExecStart decides which
    # venv is refreshed — the job carries no hardcoded path.
    #
    # `-U` is ON here and OFF for interactive `ecosystem install`, on purpose:
    # currency IS the product of this job, whereas an interactive install
    # should not silently move a dependency under whatever the caller was
    # editing.
    #
    # `|| true` because a refresh finding — one leaf whose [all] extra does
    # not resolve — is DATA in the log, not this unit failing. Measured
    # 2026-08-17: `scitex[all]` pulls 34 of the ecosystem's scitex-* packages,
    # misses 11 that are checked out, and still pins scitex-orochi (retired)
    # and scitex-dev==0.28.0 against an actual 0.51.0. A job that goes red on
    # that is a job someone disables.
    #
    # NOT a substitute for per-package venvs. A shared env has every peer
    # installed, so a MISSING dependency declaration is invisible in it by
    # construction; `--venv per-package` (the default, and what CI uses) is
    # the only thing that can see that class of defect.
    # TWO PASSES, and the second is not optional. Pass 1 may re-resolve, so
    # a later package's dependency on a sibling can replace that sibling's
    # editable install with a PyPI wheel; pass 2 (--no-deps) cannot resolve
    # anything, so it re-asserts every checkout as editable and nothing it
    # touches can clobber a peer. Measured 2026-08-17: pass 1 alone reported
    # ok=22 fail=0 and left three packages resolving to site-packages.
    # TWO POPULATIONS, BOTH REFRESHED, NEITHER ALLOWED TO FAIL QUIETLY.
    #
    # This job used to pass `--venv current` for both passes. `current` is the
    # OPT-IN mode — `install --help` says to use it "only when you
    # intentionally want every peer installed into the same env" — and it means
    # "the interpreter this job runs under", so the unit's ExecStart decided
    # which single venv got refreshed and every OTHER venv on the host was
    # refreshed by nobody.
    #
    # MEASURED on ywata-note-win 2026-08-19: the job had run three times that
    # day, exit 0 every time, while ~/proj/scitex-agent-container/.venv sat on
    # scitex-dev 0.49.2.dev103 and ~/.venv on 0.55.0. The operator brought his
    # own venv current BY HAND (`uv pip install -Ue`, 56 packages moved) and
    # asked why the automatic update had not. This is why.
    #
    # OPERATOR RULE, 2026-08-19, stated as global: "cd ~/proj/xxx && source
    # .venv/bin/activate && uv pip install -Ue .[all] must be done
    # periodically; especially when the package updated ... in any place in
    # any host", and "they must have self-update system turned on in our case
    # especially for the ones with EDITABLE installation". An editable install
    # tracks a moving checkout, so its DEPENDENCIES go stale even while the
    # package itself is current — which is exactly the 56-package gap above.
    #
    # `--venv per-package` is the DEFAULT of `ecosystem install` and creates /
    # refreshes ~/proj/<pkg>/.venv for every package. Pass 3 keeps the shared
    # runtime venv current too, because agents execute from it.
    #
    # NO `|| true` HERE. The observe-jobs use it so a drift FINDING does not
    # mark the unit failed; this job does not observe, it INSTALLS, and a
    # failed install is a failure. With `|| true` the unit reported success
    # three times while refreshing a venv nobody uses — a gate that cannot
    # fail is not a gate. `set -e` makes the first failing pass stop the job
    # loudly, which is the whole point of running it.
    "scitex-dev-venv-refresh": (
        "set -e; "
        "date -u +'== venv-refresh %Y-%m-%dT%H:%MZ =='; "
        "echo '-- pass 1/3: every ~/proj/<pkg>/.venv, with deps --'; "
        "scitex-dev ecosystem install --source editable --extras all "
        "--venv per-package --upgrade --yes; "
        "echo '-- pass 2/3: re-asserting editables (--no-deps) --'; "
        "scitex-dev ecosystem install --source editable "
        "--venv per-package --no-deps --yes; "
        "echo '-- pass 3/3: the shared runtime venv agents execute from --'; "
        "scitex-dev ecosystem install --source editable --extras all "
        "--venv current --upgrade --yes"
    ),
    # BRANCH HYGIENE — two jobs, one rule, two populations.
    #
    # The LOCAL leg runs on EVERY host because every host has its own
    # checkouts; the REMOTE leg is placed on ONE host (see
    # `_placement_provider`) because origin has ONE set of refs and a
    # per-host pass is N times the API calls for one effect — with N-1 of
    # them reporting a failure for a branch the first pass already
    # deleted.
    #
    # BOTH SHIP IN REPORT MODE, i.e. WITHOUT `--execute`, exactly as
    # `freshness-gc` does and for the same reason: constitution 2 forbids an
    # unattended first fire that mass-deletes. The measured scale of a
    # single manual pass on one host was 251 local + 155 remote
    # deletions; across seven hosts that is not a blast radius anybody
    # should discover from a log. Flip by adding ` --execute` to the
    # string below, ONCE a human has read a fleet-wide dry run.
    #
    # `|| true` on neither: this job MUTATES, and a failed sweep is a
    # failure. Its exit codes already distinguish the steady state (a
    # dirty checkout, a busy worktree, an open PR -> 0) from the thing
    # worth waking up for (a repository that could not be read -> 2).
    "scitex-dev-branch-hygiene": (
        "date -u +'== branch-hygiene %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem branch-hygiene --no-remote"
    ),
    "scitex-dev-branch-hygiene-remote": (
        "date -u +'== branch-hygiene-remote %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem branch-hygiene --no-local --remote"
    ),
    # OBSERVE-only by construction: `host-config check` never writes, and
    # it needs no privileges (the managed files under /etc are
    # world-readable), so the unprivileged periodic job can report drift
    # honestly. Converging is `host-config apply`, a deliberate root act
    # — a timer must never quietly rewrite a host's /etc.
    "scitex-dev-host-config-check": (
        "date -u +'== host-config-check %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem host-config check || true"
    ),
    # Tagged-but-not-on-PyPI alarm (audit 2026-11-29: nine releases tagged
    # and never published, the oldest for 110 days, and nothing noticed).
    # Writes cards and mails dev@ itself, so exit 1 ("findings") is the
    # steady state of a job that did its work and must NOT fail the unit;
    # exit 2 (a repository could not be audited, or a card or the mail could
    # not be delivered) MUST, or the alarm goes dark exactly when it breaks.
    "scitex-dev-pypi-publication-audit": (
        "date -u +'== pypi-publication-audit %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem audit-pypi-publication --write-cards --notify; "
        "rc=$?; [ \"$rc\" -le 1 ]"
    ),
    # Exit 1 (a seam failed) is a finding in result.json, not a failure of this
    # job; 3 (the tests could not run) is one.
    "scitex-dev-release-tests": (
        "date -u +'== release-tests %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev ecosystem test-releases --host scitex-compute-01; "
        "rc=$?; [ \"$rc\" -le 1 ]"
    ),
    # Exit 1 (pages differ from the code) is a finding, sent as a card; 3 is a failure.
    "scitex-dev-skills-drift": (
        "date -u +'== skills-drift %Y-%m-%dT%H:%MZ =='; "
        "nice -n 10 scitex-dev ecosystem validate-skills-drift --max 3; "
        "rc=$?; [ \"$rc\" -le 1 ]"
    ),
    # Agents read copies of the skill pages, and a package upgrade does not
    # change a copy. Writes nothing when all is current. No `|| true`: a page
    # that could not be refreshed is a stale page, and the log names it.
    "scitex-dev-skills-sync": (
        "date -u +'== skills-sync %Y-%m-%dT%H:%MZ =='; "
        "scitex-dev dev skills sync"
    ),
}

#: What the job ``scitex-dev-skills-drift`` says about itself.
SKILLS_DRIFT_DESCRIPTION = (
    "Daily comparison of the skill pages of three released "
    "packages with their code by a sealed AI. Runs `scitex-dev "
    "ecosystem validate-skills-drift --max 3`; one card per "
    "package with findings goes to its maintainer. Results of 90 "
    "days stay in ~/.scitex/dev/runtime/skills-drift/<UTC time>/. "
    "Off by default: it runs only on the hosts listed in "
    "_placement_provider.SKILLS_DRIFT_HOSTS. The host provides "
    "PATH (uv, sac), SCITEX_STORE_DSN and, when sac needs a "
    "special call, SCITEX_DEV_SKILLS_DRIFT_READER in "
    "~/.scitex/dev/skills-drift.env. Log at "
    "~/.scitex/dev/runtime/logs/timer-skills-drift.log."
)


__all__ = ["JOB_LOG_TARGETS", "JOB_SHELL_BODIES", "SKILLS_DRIFT_DESCRIPTION"]
