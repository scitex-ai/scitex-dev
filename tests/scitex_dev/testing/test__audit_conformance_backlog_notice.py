"""An informational backlog must not defeat a package's skip rules."""

from __future__ import annotations

import functools
import sys

import pytest

from scitex_dev._cli.audit._summary._mcp_parity_baseline import (
    MCP_PARITY_BASELINE_RELPATH,
    ParityBaseline,
    format_backlog_notice,
)
from scitex_dev.testing._audit_conformance import audit_all_for_package


def _gate(root, extra=""):
    missing = {f"api_{i}" for i in range(107)}
    baseline = ParityBaseline(root / MCP_PARITY_BASELINE_RELPATH, frozenset(missing))
    notice = format_backlog_notice("scitex-stats", missing, baseline, 126)
    output = f"ERRO:   [PS-226 §1] README.md: deferred\n{notice}\n{extra}"
    # Replay a nonzero audit through the real gate without scanning a checkout.
    audit_all_for_package(
        "scitex-stats",
        path=root,
        skip_rules=("PS-226",),
        launcher=[
            sys.executable,
            "-c",
            "import sys; print(sys.argv[1]); sys.exit(1)",
            output,
        ],
    )


def test_backlog_alongside_one_masked_finding_passes(tmp_path):
    # Arrange
    root = tmp_path
    # Act
    run_gate = functools.partial(_gate, root)
    # Assert
    with pytest.warns(UserWarning, match="1 violation"):
        run_gate()


@pytest.mark.parametrize(
    "extra,report",
    [
        ("ERRO:   [PS-999 §9] src/a.py: undeclared violation", "reported violations"),
        ("  [unrecognised] could not interpret this line", "reported violations"),
        ("Error: audit-project failed to launch", "COULD NOT RUN"),
    ],
)
def test_backlog_cannot_hide_a_failure(tmp_path, extra, report):
    # Arrange
    root = tmp_path
    # Act
    run_gate = functools.partial(_gate, root, extra)
    # Assert
    with pytest.raises(AssertionError, match=report):
        run_gate()
