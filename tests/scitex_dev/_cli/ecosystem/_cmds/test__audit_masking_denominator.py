#!/usr/bin/env python3
# Timestamp: 2026-07-30
# File: tests/scitex_dev/_cli/ecosystem/_cmds/test__audit_masking_denominator.py

"""A summary must report what it looked at, and refuse to hide what it could not read.

`classify_output` used to `continue` past any line `is_violation_line`
rejected. The summary downstream was therefore computed over a silently
narrowed set — it could print "0 unmasked error(s)" while the run exited
non-zero, because the exit code comes from the sub-auditors' return codes
and the count came from whatever survived the filter. Two inputs, one
verdict, and no way for either side to notice the disagreement.

Measured 2026-07-29 on real `audit-all` output: `ERRO: <dist>: N error(s)`
and currency-banner continuation lines both vanished through that
`continue`.

The boundary tested here is as load-bearing as the fix. Treating EVERY
unclassifiable line as unknown would sweep in ordinary framing: one real
run emitted 432 level-prefixed lines of which 431 were a single advisory
banner.

THE FIRST BOUNDARY WAS DRAWN IN THE WRONG PLACE, and this file used to
pin it there. It was "carries a level prefix", which does not survive
contact with scitex-logging: EVERY console line carries a level, so
banners and per-auditor headlines qualified. The note above says so
outright — 431 of those 432 were one banner — and two tests here asserted
that a banner continuation line and an `ERRO: <dist>: N error(s)` headline
were both "unreadable". Re-measured 2026-08-05 on this repo's own captured
audit output: 17 unreadable of 42 inspected, all 17 framing, ZERO true
positives.

That was tolerable only while `unreadable` was printed and nothing else.
It now gates the masking downgrade, and a ~100%-false-positive signal
cannot gate: it would refuse the downgrade on every run and make declared
skip-rules inert fleet-wide.

So the boundary moved to a STRUCTURAL one: a line is unreadable when it is
finding-SHAPED (payload starts with `[`) but carries no rule id, so it
cannot be attributed to a rule and therefore cannot be shown to be masked.
Headlines and banners are framing, counted only in the denominator.

WHAT THAT GIVES UP, recorded so it is not lost: `ERRO: <dist>: N error(s)`
is the auditor's OWN count, and comparing it against the classifier's count
would catch the two-inputs-one-verdict disagreement this module was written
to expose. Nothing ever implemented that comparison — the line was captured
and never reconciled. It wants its own named signal, not a seat in the
bucket that gates. Card: audit-headline-count-vs-classified-count-reconcile.
"""

import os
import subprocess
import sys

import pytest

from scitex_dev._cli.ecosystem._cmds._audit_masking import (
    classify_output,
    render_summary,
)

# Verbatim from a real audit-all run: the auditor's own HEADLINE count.
# Framing — it summarises findings, it is not one.
_HEADLINE = "ERRO: scitex-dev: 2 error(s)"
# Verbatim continuation line from the currency-gate advisory banner. Prose.
_BANNER_WARN = "WARN: Judge by CONTENTS, never by directory SIZE."
# A line the classifier CAN read and CAN attribute.
_REAL_FINDING = "ERRO:   [PA-306 §3 no-mocks] scitex-dev: tests/x.py:43: monkeypatch"
# Notices of audit-mcp-tools and audit-project: a rule does not apply because the
# package declares a capability, or a recorded backlog. Bracketed, not findings.
_NOTICES = (
    "  [capability] scitex-plt: §6 skipped (declared capability: no-mcp)"
    " — alias/no first-party MCP surface; parity does not apply to this package type",
    "  [capability] scitex-plt: PS-139 skipped (declared capability: no-mcp)",
    "  [ratchet] scitex-plt: §6 parity backlog 3/9 Python APIs without an MCP tool,"
    " recorded in .scitex/dev/mcp-parity-baseline.yaml (may only shrink)",
    "  [unchecked] scitex-io: §6 could not check 1 MCP tool(s), because the Python"
    " API of that name is None or does not load here, as for a missing optional dependency: ['h5_copy']",
    "  [left-out] scitex-sdk: §6 did not read app (ImportError: requires Django)",
)
# Framing that never claimed to be a finding.
_FRAMING = "=== audit-cli ==="
# Finding-SHAPED but unattributable: the legacy severity marker survived and
# the rule-id bracket did not, so no rule can be named for it.
_UNATTRIBUTABLE = "ERRO:   [E] scitex-dev: tests/x.py:43: rule id missing"


def test_a_finding_shaped_line_with_no_rule_id_is_recorded_as_unreadable():
    # Arrange — it presents as a finding but names no rule, so it cannot be
    # shown to be covered by a declared skip. The genuine UNKNOWN.
    text = _UNATTRIBUTABLE
    # Act
    report = classify_output(text, [])
    # Assert
    assert len(report.unreadable) == 1


def test_an_auditor_headline_is_framing_not_an_unreadable_finding():
    # Arrange — `ERRO: <dist>: N error(s)` summarises findings; it is not
    # one, and the findings it counts are classified on their own lines.
    # This assertion is INVERTED from the original: it used to demand the
    # headline be unreadable, which is why the signal was ~100% false
    # positive and unfit to gate the masking downgrade.
    text = _HEADLINE
    # Act
    report = classify_output(text, [])
    # Assert
    assert report.unreadable == []


@pytest.mark.parametrize("line", _NOTICES)
def test_a_bracketed_notice_is_framing(line):
    # Arrange
    text = line
    # Act
    report = classify_output(text, [])
    # Assert
    assert (report.unreadable, report.unmasked, report.inspected) == ([], [], 1)


def test_a_readable_finding_is_not_counted_as_unreadable():
    # Arrange
    text = _REAL_FINDING
    # Act
    report = classify_output(text, [])
    # Assert
    assert report.unreadable == []


def test_framing_without_a_level_prefix_is_not_unreadable():
    # Arrange — a gate that cannot pass is as broken as one that cannot
    # fail; sweeping in framing would manufacture findings from banners.
    text = _FRAMING
    # Act
    report = classify_output(text, [])
    # Assert
    assert report.unreadable == []


def test_a_banner_continuation_line_is_framing_not_unreadable():
    # Arrange — wearing a level prefix is not a claim to be a finding:
    # scitex-logging prefixes EVERY console line. This file's own header
    # records a real run of 432 level-prefixed lines, 431 of them this one
    # banner. Counting those as unknowns is what made the bucket useless.
    text = _BANNER_WARN
    # Act
    report = classify_output(text, [])
    # Assert
    assert report.unreadable == []


def test_the_denominator_counts_every_non_blank_line():
    # Arrange
    text = f"{_FRAMING}\n\n{_REAL_FINDING}\n{_HEADLINE}\n"
    # Act
    report = classify_output(text, [])
    # Assert — blank lines are not evidence of anything.
    assert report.inspected == 3


def test_the_summary_states_its_denominator():
    # Arrange
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=40,
        unreadable=0,
        exit_code=0,
    )
    # Assert
    assert "40 line(s) inspected" in line


def test_the_summary_names_unreadable_lines_when_present():
    # Arrange
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=40,
        unreadable=3,
        exit_code=1,
    )
    # Assert
    assert "3 UNREADABLE" in line


def test_the_summary_says_unreadable_lines_are_not_clean():
    # Arrange — "0 errors, 3 unreadable" must not read as a pass.
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=40,
        unreadable=3,
        exit_code=1,
    )
    # Assert
    assert "NOT counted as clean" in line


def test_the_summary_omits_the_unreadable_clause_when_there_are_none():
    # Arrange
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=40,
        unreadable=0,
        exit_code=0,
    )
    # Assert
    assert "UNREADABLE" not in line


def test_a_summary_cannot_be_rendered_without_its_denominator():
    # Arrange — the enforcement that survives a tired author: omitting the
    # denominator is a TypeError at the call site, not a habit to remember.
    call = lambda: render_summary(  # noqa: E731
        "scitex-dev", unmasked_errors=0, masked=0, declared=0
    )
    # Act
    raised = pytest.raises(TypeError)
    # Assert
    with raised:
        call()


# --------------------------------------------------------------------- #
# The tally is not the verdict (scitex-dev#593)                          #
# --------------------------------------------------------------------- #
#
# `audit-skills` fails on ANY finding; `audit-project` takes a `--severity`
# floor documented as "W/I findings never fail CI on their own". So a
# W-severity `SK-302` sets the exit code while this line reports zero
# errors. Measured on 0.47.0 with ZERO skip-rules declared, so it is not
# the masking defect above:
#
#     WARN:   [SK-302 §3 leaf-not-linked-from-skill-md] ...
#     summary: sac: 0 unmasked error(s) (+4 warning/info finding(s)), ...
#     exit=1
#
# The count is CORRECT. What was wrong is that the line reads as a verdict
# and is not one. The exit-code semantics are deliberate on both sides and
# are NOT touched here — only what the line claims about itself.


def test_a_red_run_with_no_errors_says_it_exited_non_zero():
    # Arrange — the exact measured shape: warn-tier findings, zero errors.
    # Act
    line = render_summary(
        "scitex-agent-container",
        unmasked_errors=0,
        unmasked_total=4,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=1,
    )
    # Assert
    assert "EXITED 1" in line


def test_a_red_run_with_no_errors_says_it_is_not_the_verdict():
    # Arrange
    # Act
    line = render_summary(
        "scitex-agent-container",
        unmasked_errors=0,
        unmasked_total=4,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=1,
    )
    # Assert
    assert "TALLY, not the verdict" in line


def test_a_red_run_with_no_errors_names_the_auditor_that_has_no_floor():
    """Naming audit-skills is what turns 'confusing' into 'go look there'."""
    # Arrange
    # Act
    line = render_summary(
        "scitex-agent-container",
        unmasked_errors=0,
        unmasked_total=4,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=1,
    )
    # Assert
    assert "audit-skills" in line


def test_a_green_run_is_not_given_the_caveat():
    """A caveat printed on every run is a caveat nobody reads."""
    # Arrange
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=0,
    )
    # Assert
    assert "TALLY" not in line


def test_a_red_run_that_already_counted_errors_is_not_given_the_caveat():
    """With a non-zero error count the line already explains the exit."""
    # Arrange
    # Act
    line = render_summary(
        "scitex-dev",
        unmasked_errors=3,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=1,
    )
    # Assert
    assert "TALLY" not in line


def test_the_counts_are_left_exactly_as_they_were():
    """Display fix only — the tally itself was never wrong."""
    # Arrange
    # Act
    line = render_summary(
        "scitex-agent-container",
        unmasked_errors=0,
        unmasked_total=4,
        masked=0,
        declared=0,
        inspected=42,
        unreadable=0,
        exit_code=1,
    )
    # Assert
    assert "0 unmasked error(s) (+4 warning/info finding(s))" in line


def test_a_summary_cannot_be_rendered_without_saying_how_the_run_ended():
    # Arrange — same tired-author enforcement as the denominator above: a
    # dropped exit_code silently restores the line that reads as a verdict.
    call = lambda: render_summary(  # noqa: E731
        "scitex-dev",
        unmasked_errors=0,
        masked=0,
        declared=0,
        inspected=40,
        unreadable=0,
    )
    # Act
    raised = pytest.raises(TypeError)
    # Assert
    with raised:
        call()


def test_actual_logging_console_findings_are_counted():
    # Arrange
    code = """
from click import style
from scitex_logging import getConsole
console = getConsole('owned.audit.tally')
console.error(style('  [PA-307 §3 test-quality] owned: real error', fg='red'))
console.warning(style('  [§12] owned: real warning', fg='yellow'))
"""
    # Act
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=20,
        env={**os.environ, "SCITEX_LOGGING_LEVEL": "warning"}, check=False,
    )
    raw = result.stdout + result.stderr
    report = classify_output(raw, [])
    # Assert
    assert (result.returncode, "\x1b[" in raw, report.unmasked_error_count, report.unmasked_count,
            len(report.unreadable)) == (0, True, 1, 2, 0), result.stderr
