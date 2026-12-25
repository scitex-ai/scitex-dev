#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/__init__.py
"""Tag-vs-PyPI publication audit for a GitHub organisation.

Detects releases that were tagged (``v*``) but never reached PyPI, which
nothing used to notice: an audit on 2026-11-29 found nine such releases
in scitex-ai, the oldest unpublished for 110 days. For every repository
the highest PEP 440 ``v*`` tag is compared with PyPI's PEP 691 simple
index; a tag missing for longer than ``threshold_hours`` is a finding.

Findings become one blocked scitex-cards card per (repository, tag) and
one batched ops mail per run. The CLI is
``scitex-dev ecosystem audit-pypi-publication``; the timer (15 min) is the
federated job ``scitex-dev-pypi-publication-audit``.
"""

from ._alert import build_dedupe_key, compose_alert, send_alert
from ._bulk import BulkSource
from ._cards import ScitexCardsStore, build_card_id, write_cards
from ._config import AuditConfig, load_config
from ._fetch import GhCliSource, fetch_pypi_versions
from ._model import RepoInfo, RepoResult, classify_release, select_latest_tag
from ._run import classify_repo, run_audit, summarize_results

__all__ = [
    "AuditConfig",
    "BulkSource",
    "GhCliSource",
    "RepoInfo",
    "RepoResult",
    "ScitexCardsStore",
    "build_card_id",
    "build_dedupe_key",
    "classify_release",
    "classify_repo",
    "compose_alert",
    "fetch_pypi_versions",
    "load_config",
    "run_audit",
    "select_latest_tag",
    "send_alert",
    "summarize_results",
    "write_cards",
]

# EOF
