#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_run.py
"""Walk the organisation and classify every repository's latest ``v*`` tag."""

from __future__ import annotations

from datetime import datetime, timezone

from ._config import AuditConfig
from ._fetch import GitHubSource, PyPIFetcher, read_dist_name
from ._model import (
    CLASSES,
    ERROR,
    NO_PYPROJECT,
    NO_TAG,
    OK,
    SKIPPED,
    RepoInfo,
    RepoResult,
    classify_release,
    classify_untagged,
    select_latest_tag,
)


def classify_repo(
    info: RepoInfo,
    cfg: AuditConfig,
    github: GitHubSource,
    fetch_pypi: PyPIFetcher,
    now: datetime,
) -> RepoResult:
    """One repository's verdict. Never raises: a failure is an ``error`` row."""
    name = info.name
    if info.archived:
        return RepoResult(repo=name, klass=SKIPPED, detail="archived")
    if info.fork:
        return RepoResult(repo=name, klass=SKIPPED, detail="fork")
    if name in cfg.skip_repos:
        return RepoResult(
            repo=name, klass=SKIPPED, detail=f"config: {cfg.skip_repos[name]}"
        )
    try:
        tag = select_latest_tag(
            github.list_tags(cfg.org, name), cfg.ignore_tags.get(name, ())
        )
        # The dist name as released: pyproject at the tag, else the default branch.
        ref = tag or info.default_branch
        pyproject = github.read_file(cfg.org, name, "pyproject.toml", ref)
        if pyproject is None and tag is not None:
            pyproject = github.read_file(
                cfg.org, name, "pyproject.toml", info.default_branch
            )
        if pyproject is None:
            return RepoResult(repo=name, klass=NO_PYPROJECT, tag=tag)
        dist = cfg.dist_overrides.get(name) or read_dist_name(pyproject)
        if not dist:
            return RepoResult(
                repo=name,
                klass=NO_PYPROJECT,
                tag=tag,
                detail="pyproject has no [project].name",
            )
        if tag is None:
            return RepoResult(repo=name, klass=NO_TAG, dist=dist)
        tag_date = github.read_tag_date(cfg.org, name, tag)

        def judge(dist: str) -> RepoResult:
            return classify_release(
                repo=name,
                dist=dist,
                tag=tag,
                tag_date=tag_date,
                pypi_versions=fetch_pypi(dist),
                now=now,
                threshold_hours=cfg.threshold_hours,
            )

        result = judge(dist)
        if (
            result.klass != OK
            and name not in cfg.dist_overrides
            and hasattr(github, "read_released")
        ):
            # The name of the default branch may be newer than the release.
            released = read_dist_name(github.read_released(cfg.org, name, tag) or "")
            if released and released != dist:
                result = judge(released)
        if result.is_alert and hasattr(github, "why_unpublished"):
            result.detail += f"; {github.why_unpublished(cfg.org, name, tag)}"
        if result.klass == OK and hasattr(github, "read_untagged"):
            waiting = github.read_untagged(cfg.org, name)
            if waiting:
                result = classify_untagged(result, *waiting, now, cfg.threshold_hours)
        return result
    except Exception as exc:  # noqa: BLE001 -- one bad repo must not hide the others
        return RepoResult(
            repo=name, klass=ERROR, detail=f"{type(exc).__name__}: {exc}"[:300]
        )


def run_audit(
    cfg: AuditConfig,
    github: GitHubSource,
    fetch_pypi: PyPIFetcher,
    *,
    now: datetime | None = None,
    only: tuple = (),
) -> list[RepoResult]:
    """Classify every repository of ``cfg.org`` (or only the named ones)."""
    now = now or datetime.now(timezone.utc)
    repos = sorted(github.list_repos(cfg.org), key=lambda r: r.name)
    if only:
        repos = [r for r in repos if r.name in only]
    return [classify_repo(info, cfg, github, fetch_pypi, now) for info in repos]


def summarize_results(results: list[RepoResult]) -> dict:
    """Counts per class (every class present, zero included)."""
    counts = {klass: 0 for klass in CLASSES}
    for result in results:
        counts[result.klass] += 1
    return counts


# EOF
