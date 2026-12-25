#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_fetch.py
"""The two network edges of the audit: GitHub (through ``gh api``) and PyPI.

Both are INJECTED into :func:`._run.run_audit`, so the tests drive the
real orchestration with plain data objects and never touch the network.

PyPI's source of truth is the PEP 691 simple index
(``https://pypi.org/simple/<name>/`` with
``Accept: application/vnd.pypi.simple.v1+json``), not the JSON summary
API, whose CDN cache can lag a fresh upload.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from ._model import RepoInfo

try:  # Python >= 3.11
    import tomllib
except ImportError:  # pragma: no cover - exercised on 3.9/3.10 only
    import tomli as tomllib  # type: ignore[no-redef]

PEP691_ACCEPT = "application/vnd.pypi.simple.v1+json"
PYPI_SIMPLE_URL = "https://pypi.org/simple/{name}/"
HTTP_TIMEOUT_S = 30.0


class NotFound(Exception):
    """The remote answered 404 for this object."""


class GitHubSource(Protocol):
    """What the audit needs from GitHub. :class:`GhCliSource` is the real one."""

    def list_repos(self, org: str) -> list[RepoInfo]: ...

    def list_tags(self, org: str, repo: str) -> list[str]: ...

    def read_file(self, org: str, repo: str, path: str, ref: str) -> str | None: ...

    def read_tag_date(self, org: str, repo: str, tag: str) -> datetime: ...


#: ``fetch_pypi_versions`` signature: dist name -> versions, or None (no project).
PyPIFetcher = Callable[[str], "list | None"]


def parse_github_datetime(raw: str) -> datetime:
    """``2026-08-11T03:04:05Z`` -> an aware ``datetime``."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def read_dist_name(pyproject_text: str) -> str | None:
    """``[project].name`` of a pyproject.toml, or None when it declares none."""
    data = tomllib.loads(pyproject_text)
    name = (data.get("project") or {}).get("name")
    return str(name) if name else None


def read_version(pyproject_text: str) -> str | None:
    """``[project].version``, or None when it is absent or computed at build time."""
    data = tomllib.loads(pyproject_text)
    version = (data.get("project") or {}).get("version")
    return str(version) if version else None


class GhCliSource:
    """:class:`GitHubSource` over the authenticated ``gh`` CLI."""

    def __init__(self, gh: str = "gh", timeout_s: float = 60.0) -> None:
        self._gh = gh
        self._timeout_s = timeout_s

    def _api(self, *args: str) -> str:
        proc = subprocess.run(
            [self._gh, "api", *args],
            capture_output=True,
            text=True,
            timeout=self._timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            if "HTTP 404" in err or "Not Found" in err:
                raise NotFound(args[0])
            raise RuntimeError(f"gh api {args[0]} failed: {err[-300:]}")
        return proc.stdout

    def list_repos(self, org: str) -> list[RepoInfo]:
        jq = ".[] | {name, archived, fork, default_branch}"
        out = self._api(f"orgs/{org}/repos?per_page=100", "--paginate", "--jq", jq)
        rows = [json.loads(line) for line in out.splitlines() if line.strip()]
        return [
            RepoInfo(
                name=r["name"],
                archived=bool(r.get("archived")),
                fork=bool(r.get("fork")),
                default_branch=r.get("default_branch") or "main",
            )
            for r in rows
        ]

    def list_tags(self, org: str, repo: str) -> list[str]:
        try:
            out = self._api(
                f"repos/{org}/{repo}/git/matching-refs/tags/v",
                "--paginate",
                "--jq",
                ".[].ref",
            )
        except NotFound:
            return []
        prefix = "refs/tags/"
        return [
            line[len(prefix) :] for line in out.splitlines() if line.startswith(prefix)
        ]

    def read_file(self, org: str, repo: str, path: str, ref: str) -> str | None:
        try:
            return self._api(
                f"repos/{org}/{repo}/contents/{path}?ref={ref}",
                "-H",
                "Accept: application/vnd.github.raw",
            )
        except NotFound:
            return None

    def read_tag_date(self, org: str, repo: str, tag: str) -> datetime:
        """Tagger date of an annotated tag, else the tagged commit's date."""
        ref = json.loads(self._api(f"repos/{org}/{repo}/git/ref/tags/{tag}"))
        obj = ref["object"]
        if obj["type"] == "tag":
            tag_obj = json.loads(self._api(f"repos/{org}/{repo}/git/tags/{obj['sha']}"))
            return parse_github_datetime(tag_obj["tagger"]["date"])
        commit = json.loads(self._api(f"repos/{org}/{repo}/git/commits/{obj['sha']}"))
        return parse_github_datetime(commit["committer"]["date"])


def fetch_pypi_versions(dist: str, *, opener=urllib.request.urlopen) -> list | None:
    """Every version PyPI's PEP 691 index lists for ``dist``; None on 404.

    Any other failure RAISES: an unreachable index is not "unpublished".
    """
    request = urllib.request.Request(
        PYPI_SIMPLE_URL.format(name=dist),
        headers={"Accept": PEP691_ACCEPT, "User-Agent": "scitex-dev-pypi-audit"},
    )
    try:
        with opener(request, timeout=HTTP_TIMEOUT_S) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    versions = payload.get("versions")
    if versions is None:  # api-version 1.0 has no `versions`; refuse to guess
        raise RuntimeError(
            f"PEP 691 index for {dist!r} carries no 'versions' "
            f"(api-version {payload.get('meta', {}).get('api-version')})"
        )
    return list(versions)


# EOF
