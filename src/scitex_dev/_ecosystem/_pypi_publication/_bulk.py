#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_bulk.py
"""The whole organisation in one GraphQL request per 25 repositories.

:class:`._fetch.GhCliSource` asks GitHub three to five times per repository.
That is fine once a day, but not every few minutes on one shared account.
This source reads names, newest tags, their dates and ``pyproject.toml`` at
once and then answers every question from memory.

Limits, on purpose: only the ``TAGS`` newest ``v*`` tags of a repository are
read, and ``pyproject.toml`` comes from the default branch.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import datetime

from ._fetch import parse_github_datetime
from ._model import RepoInfo

#: GitHub gave up (HTTP 502) on 100 repositories with their tags at once.
REPOS, TAGS = 25, 20
QUERY = """
query($org: String!, $after: String) {
  organization(login: $org) {
    repositories(first: %d, after: $after, orderBy: {field: NAME, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name isArchived isFork
        defaultBranchRef { name }
        object(expression: "HEAD:pyproject.toml") { ... on Blob { text } }
        refs(refPrefix: "refs/tags/", query: "v", first: %d,
             orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
          nodes { name target {
            ... on Tag { tagger { date } }
            ... on Commit { committedDate }
          } }
        }
      }
    }
  }
}
""" % (REPOS, TAGS)


def ask_gh(variables: dict) -> dict:
    """One GraphQL request through the authenticated ``gh`` CLI."""
    args = ["gh", "api", "graphql", "-f", f"query={QUERY}"]
    for key, value in variables.items():
        args += ["-f", f"{key}={value}"]
    proc = subprocess.run(
        args, capture_output=True, text=True, timeout=60, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh api graphql failed: {(proc.stderr or proc.stdout).strip()[-300:]}")
    return json.loads(proc.stdout)


class BulkSource:
    """:class:`._fetch.GitHubSource` that asks once and remembers."""

    def __init__(self, ask: Callable[[dict], dict] = ask_gh) -> None:
        self._ask = ask
        self._repos: dict[str, dict] = {}

    def list_repos(self, org: str) -> list[RepoInfo]:
        self._repos, after = {}, None
        while True:
            answer = self._ask({"org": org, **({"after": after} if after else {})})
            if answer.get("errors"):
                raise RuntimeError(f"GitHub GraphQL: {answer['errors'][0].get('message')}")
            page = answer["data"]["organization"]["repositories"]
            self._repos.update({node["name"]: node for node in page["nodes"]})
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
        return [
            RepoInfo(
                name=name,
                archived=node["isArchived"],
                fork=node["isFork"],
                default_branch=(node["defaultBranchRef"] or {}).get("name") or "main",
            )
            for name, node in self._repos.items()
        ]

    def _tags(self, repo: str) -> dict:
        refs = self._repos[repo]["refs"] or {"nodes": []}
        return {t["name"]: t["target"] for t in refs["nodes"] if t["name"].startswith("v")}

    def list_tags(self, org: str, repo: str) -> list[str]:
        return list(self._tags(repo))

    def read_file(self, org: str, repo: str, path: str, ref: str) -> str | None:
        if path != "pyproject.toml":
            raise ValueError(f"BulkSource reads pyproject.toml only, not {path!r}")
        return (self._repos[repo]["object"] or {}).get("text")

    def read_tag_date(self, org: str, repo: str, tag: str) -> datetime:
        target = self._tags(repo)[tag]
        raw = target.get("committedDate") or (target.get("tagger") or {}).get("date")
        if not raw:
            raise ValueError(f"tag {tag} of {repo} has no date")
        return parse_github_datetime(raw)


# EOF
