#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_alert.py
"""One batched ops mail per run, listing every unpublished release.

Sent as a scitex-notification PROFILE (default ``ops``: From
``no-reply@scitex.ai`` To ``dev@scitex.ai``, configured on the running
host by ``SCITEX_NOTIFICATION_PROFILE_OPS_*``), in the package's
``notice`` template. It never falls back to another mail path: a missing
package or an unusable profile RAISES, and the command exits non-zero.
"""

from __future__ import annotations

import hashlib
import socket
from collections.abc import Sequence

from ._model import UNTAGGED, RepoResult

AGENT_NAME = "scitex-dev"
#: Notice bodies are capped at 40 content lines; keep room for the rest.
MAX_LISTED = 30


def compose_alert(
    findings: Sequence[RepoResult], org: str, host: str | None = None
) -> dict:
    """Notice data (for ``render_template("notice", ...)``) for ``findings``."""
    host = host or socket.gethostname()
    ordered = sorted(findings, key=lambda r: -(r.age_hours or 0))
    lines = [
        " ".join(
            f"{r.repo} {r.tag} (dist {r.dist}): {'not tagged, on the branch since' if r.klass == UNTAGGED else 'not on PyPI, tagged'} {r.tag_date[:10]} "
            f"({r.age_hours:g}h ago), PyPI latest {r.pypi_latest or 'none'}".split()
        )[:190]
        for r in ordered[:MAX_LISTED]
    ]
    if len(ordered) > MAX_LISTED:
        lines.append(
            f"+{len(ordered) - MAX_LISTED} more: scitex-dev ecosystem audit-pypi-publication --json"
        )
    return {
        "kind": "FYI",
        "title": f"{len(findings)} {org} release(s) tagged but not on PyPI",
        "done": lines,
        "running": [
            f"tag-vs-PyPI (PEP 691) audit every 15 minutes of {org} on {host}",
            "one card per (repo, tag) for the owner agent, in scope org-ci; it closes itself once PyPI has the tag",
        ],
        "meta": {"agent": AGENT_NAME, "host": host, "refs": "-"},
    }


def build_dedupe_key(findings: Sequence[RepoResult]) -> str:
    """Same set of (repo, tag) -> same key, so a re-run inside the window is quiet."""
    ids = sorted(f"{r.repo}@{r.tag}" for r in findings)
    digest = hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]
    return f"scitex-dev-pypi-publication-audit:{digest}"


def send_alert(
    findings: Sequence[RepoResult],
    org: str,
    *,
    profile: str,
    dedupe_window_hours: float,
    dry_run: bool = False,
    host: str | None = None,
) -> dict:
    """Render and send one notice via ``profile``; returns the package's result.

    ``status`` is ``sent`` / ``suppressed`` (same findings inside the
    window) / ``dry_run``. SMTP errors propagate.
    """
    try:
        import scitex_notification as stxn
    except ImportError as exc:
        raise ImportError(
            "the ops alert needs scitex-notification>=0.3.2 (sender profiles + notice template)"
        ) from exc
    data = compose_alert(findings, org, host)
    subject, body = stxn.render_template("notice", data)
    html = stxn.render_message_html("notice", subject, body)
    return stxn.send_with_profile(
        profile,
        subject,
        body,
        template="notice",
        dedupe_key=build_dedupe_key(findings),
        dedupe_window_s=dedupe_window_hours * 3600.0,
        dry_run=dry_run,
        html_body=html,
    )


# EOF
