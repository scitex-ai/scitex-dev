#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_cards.py
"""One open scitex-cards card per unpublished (repository, tag).

The card id is derived from (repository, tag), so a daily run UPDATES the
card it opened yesterday instead of adding a second one. A card a human
closed is left alone (reported, never reopened). An open card whose
repository now has its latest tag on PyPI is resolved with a comment.

The store is INJECTED (:class:`CardStore`); :class:`ScitexCardsStore`
is the real adapter, and the tests use an in-memory one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Protocol

from ._config import CardConfig
from ._model import OK, UNTAGGED, RepoResult

OPEN_STATUSES = ("blocked", "in_progress", "deferred")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


class CardStore(Protocol):
    def get(self, card_id: str) -> dict | None: ...

    def add(self, **fields) -> dict: ...

    def update(self, card_id: str, **fields) -> dict: ...

    def comment(self, card_id: str, text: str, by: str) -> None: ...

    def complete(self, card_id: str, by: str) -> None: ...

    def list_by_prefix(self, prefix: str) -> list[dict]: ...


def build_card_id(prefix: str, repo: str, tag: str) -> str:
    """``pypi-unpublished`` + ``scitex-plt`` + ``v0.24.9`` -> ``pypi-unpublished-scitex-plt-v0-24-9``."""
    slug = _SLUG_RE.sub("-", f"{prefix}-{repo}-{tag}".lower()).strip("-")
    return slug


def build_card_fields(result: RepoResult, cfg: CardConfig, now: datetime) -> dict:
    """The fields every write of this card carries (create and update alike)."""
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    state = "on the default branch but not tagged" if result.klass == UNTAGGED else "tagged but not on PyPI"
    return dict(
        title=(
            f"[PyPI] {result.repo} {result.tag} {state} "
            f"({result.age_hours:g}h; PyPI latest {result.pypi_latest or 'none'})"
        ),
        status=cfg.status,
        blocker=cfg.blocker,
        task=(
            f"{result.dist} {result.tag} (repo {result.repo}) is {state} since "
            f"{result.tag_date}. Find where the release stopped, fix it, and publish "
            "(or re-release with a new tag). "
            f"{result.detail}"
        ),
        note=f"audit {stamp}: {result.detail}",
        goal=f"{result.dist} {result.tag} (or a newer tag) is on PyPI",
        last_activity=stamp,
    )


def write_cards(
    results: Sequence[RepoResult],
    cfg: CardConfig,
    store: CardStore,
    now: datetime,
    *,
    dry_run: bool = False,
) -> list[dict]:
    """Open/update a card per alert and resolve cards whose repo is now OK.

    Returns one action record per card touched (or that would be touched
    under ``dry_run``): ``created`` / ``updated`` / ``closed-left-alone`` /
    ``resolved``.
    """
    actions: list[dict] = []
    alert_ids = set()
    for result in results:
        if not result.is_alert:
            continue
        card_id = build_card_id(cfg.id_prefix, result.repo, result.tag)
        alert_ids.add(card_id)
        fields = build_card_fields(result, cfg, now)
        existing = store.get(card_id)
        record = {"card_id": card_id, "repo": result.repo, "tag": result.tag}
        if existing is None:
            action = "created"
            if not dry_run:
                store.add(
                    id=card_id,
                    scope=cfg.scope,
                    project=cfg.project,
                    repo=result.repo,
                    kind="task",
                    created_by=cfg.created_by,
                    assignee=cfg.owner_of(result.repo),
                    agent=cfg.owner_of(result.repo),
                    **fields,
                )
        elif existing.get("status") in OPEN_STATUSES:
            action = "updated"
            if not dry_run:
                store.update(card_id, **fields)
        else:
            action = "closed-left-alone"
        actions.append({**record, "action": action, "dry_run": dry_run})
    actions.extend(_resolve_published(results, cfg, store, alert_ids, dry_run=dry_run))
    return actions


def _resolve_published(
    results: Iterable[RepoResult],
    cfg: CardConfig,
    store: CardStore,
    alert_ids: set,
    *,
    dry_run: bool,
) -> list[dict]:
    """Close open cards of repositories whose latest tag is now on PyPI.

    Only repositories classified OK in THIS run qualify: a repository that
    errored or was skipped says nothing about its card.
    """
    ok = {r.repo: r for r in results if r.klass == OK}
    actions = []
    for card in store.list_by_prefix(cfg.id_prefix + "-"):
        card_id = card.get("id", "")
        repo = card.get("repo")
        if (
            card_id in alert_ids
            or repo not in ok
            or card.get("status") not in OPEN_STATUSES
        ):
            continue
        latest = ok[repo]
        if not dry_run:
            store.comment(
                card_id,
                f"Resolved by the audit: {repo} latest tag {latest.tag} is on PyPI "
                f"(PyPI latest {latest.pypi_latest}).",
                cfg.created_by,
            )
            store.complete(card_id, cfg.created_by)
        actions.append(
            {
                "card_id": card_id,
                "repo": repo,
                "tag": latest.tag,
                "action": "resolved",
                "dry_run": dry_run,
            }
        )
    return actions


class ScitexCardsStore:
    """:class:`CardStore` over the scitex-cards Python API (resolved store).

    The store is whatever scitex-cards resolves (``SCITEX_STORE_DSN`` on a
    fleet host). Imported lazily so the audit runs read-only without it.
    """

    def __init__(self) -> None:
        # Guarded, never declared: scitex-cards depends on scitex-dev, so a
        # declaration would close a cycle (see pyproject `[dev]`). Missing it
        # is a loud error naming the fix, never a silent skip.
        try:
            import scitex_cards
        except ImportError as exc:
            raise ImportError(
                "--write-cards needs scitex-cards: pip install scitex-cards"
            ) from exc

        self._cards = scitex_cards

    def get(self, card_id: str) -> dict | None:
        try:
            return self._cards.get_task(None, card_id)
        except self._cards.TaskNotFoundError:
            return None

    def add(self, **fields) -> dict:
        return self._cards.add_task(None, **fields)

    def update(self, card_id: str, **fields) -> dict:
        return self._cards.update_task(None, card_id, **fields)

    def comment(self, card_id: str, text: str, by: str) -> None:
        self._cards.comment_task(None, card_id, text, by=by)

    def complete(self, card_id: str, by: str) -> None:
        self._cards.complete_task(None, card_id, by=by)

    def list_by_prefix(self, prefix: str) -> list[dict]:
        return list(self._cards.list_tasks(None, id_prefix=prefix, scope=""))


# EOF
