"""Data-only fakes for the publication audit: no network, no store, no mocks."""

from __future__ import annotations

from datetime import datetime, timezone

from scitex_dev._ecosystem._pypi_publication import RepoInfo
from scitex_dev._ecosystem._pypi_publication._fetch import NotFound

NOW = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)


def pyproject(name: str) -> str:
    return f'[project]\nname = "{name}"\nversion = "0.0.0"\n'


class FakeGitHub:
    """A GitHub organisation held in dicts. ``boom`` repos raise on tag listing."""

    def __init__(self, repos, tags=None, files=None, dates=None, boom=()):
        self.repos = repos
        self.tags = tags or {}
        self.files = files or {}  # (repo, ref) -> pyproject text
        self.dates = dates or {}  # (repo, tag) -> datetime
        self.boom = set(boom)

    def list_repos(self, org):
        return list(self.repos)

    def list_tags(self, org, repo):
        if repo in self.boom:
            raise RuntimeError("gh api failed: HTTP 502")
        return list(self.tags.get(repo, []))

    def read_file(self, org, repo, path, ref):
        return self.files.get((repo, ref))

    def read_tag_date(self, org, repo, tag):
        if (repo, tag) not in self.dates:
            raise NotFound(tag)
        return self.dates[(repo, tag)]


class FakePyPI:
    """dist -> versions; a dist absent from the map is a 404 (None)."""

    def __init__(self, versions):
        self.versions = versions
        self.asked = []

    def __call__(self, dist):
        self.asked.append(dist)
        return self.versions.get(dist)


class MemoryCardStore:
    """An in-memory CardStore that records every write."""

    def __init__(self, cards=None):
        self.cards = {c["id"]: dict(c) for c in (cards or [])}
        self.comments = []

    def get(self, card_id):
        card = self.cards.get(card_id)
        return dict(card) if card else None

    def add(self, **fields):
        assert fields["id"] not in self.cards, "duplicate card"
        self.cards[fields["id"]] = dict(fields)
        return dict(fields)

    def update(self, card_id, **fields):
        self.cards[card_id].update(fields)
        return dict(self.cards[card_id])

    def comment(self, card_id, text, by):
        self.comments.append((card_id, text, by))

    def complete(self, card_id, by):
        self.cards[card_id]["status"] = "done"

    def list_by_prefix(self, prefix):
        return [dict(c) for i, c in self.cards.items() if i.startswith(prefix)]


def repo(name, **kw):
    return RepoInfo(name=name, **kw)
