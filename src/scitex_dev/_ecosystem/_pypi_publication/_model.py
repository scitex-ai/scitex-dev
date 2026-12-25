#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_model.py
"""Pure classification for the tag-vs-PyPI publication audit.

No network, no store, no clock: every input is passed in, so the rule
that decides "this release was tagged and never reached PyPI" is tested
exhaustively without fakes for anything but data.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from packaging.version import InvalidVersion, Version

#: Tagged, absent from PyPI, older than the threshold. The only alert class.
UNPUBLISHED = "tagged-not-published"
#: Tagged, absent from PyPI, but younger than the threshold (release in flight).
PENDING = "tagged-pending"
#: The default branch carries a newer version than any tag, for longer than the threshold.
UNTAGGED = "version-not-tagged"
OK = "ok"
#: pyproject present, but PyPI has no such project (info, never an alert).
NO_PYPI = "no-pypi"
NO_TAG = "no-tag"
NO_PYPROJECT = "no-pyproject"
SKIPPED = "skipped"
ERROR = "error"

CLASSES = (UNPUBLISHED, UNTAGGED, PENDING, OK, NO_PYPI, NO_TAG, NO_PYPROJECT, SKIPPED, ERROR)


@dataclass(frozen=True)
class RepoInfo:
    """One repository of the organisation, as the GitHub listing reports it."""

    name: str
    archived: bool = False
    fork: bool = False
    default_branch: str = "main"


@dataclass
class RepoResult:
    """The verdict for one repository. A fixed shape whatever the class."""

    repo: str
    klass: str
    dist: str | None = None
    tag: str | None = None
    tag_date: str | None = None
    age_hours: float | None = None
    pypi_latest: str | None = None
    detail: str = ""

    @property
    def is_alert(self) -> bool:
        return self.klass in (UNPUBLISHED, UNTAGGED)

    def to_dict(self) -> dict:
        out = asdict(self)
        out["class"] = out.pop("klass")
        return out


def parse_tag_version(tag: str) -> Version | None:
    """``v1.2.3`` -> ``Version("1.2.3")``; anything not ``v`` + PEP 440 -> None."""
    if not tag.startswith("v"):
        return None
    try:
        return Version(tag[1:])
    except InvalidVersion:
        return None


def select_latest_tag(tags: Iterable[str], ignore: Sequence[str] = ()) -> str | None:
    """The highest PEP 440 ``v*`` tag, pre-releases included; None if none parse."""
    best: tuple[Version, str] | None = None
    for tag in tags:
        if tag in ignore:
            continue
        version = parse_tag_version(tag)
        if version is not None and (best is None or version > best[0]):
            best = (version, tag)
    return best[1] if best else None


def select_latest_version(versions: Iterable[str]) -> str | None:
    """The highest PEP 440 version string of ``versions`` (unparseable ones dropped)."""
    parsed = []
    for raw in versions:
        try:
            parsed.append((Version(raw), raw))
        except InvalidVersion:
            continue
    return max(parsed)[1] if parsed else None


def classify_untagged(
    result: RepoResult, version: str, since: datetime, now: datetime, threshold_hours: float
) -> RepoResult:
    """Turn a published repository into a finding when its next release never started."""
    tag = f"v{version}"
    newest, waiting = parse_tag_version(result.tag or ""), parse_tag_version(tag)
    age_hours = round((now - since).total_seconds() / 3600.0, 1)
    if waiting is None or (newest and waiting <= newest) or age_hours <= threshold_hours:
        return result
    return replace(
        result,
        klass=UNTAGGED,
        tag=tag,
        tag_date=since.isoformat(),
        age_hours=age_hours,
        detail=(
            f"version {version} is on the default branch for {age_hours:g}h without a tag "
            f"(newest tag {result.tag}): the release never started"
        ),
    )


def classify_release(
    *,
    repo: str,
    dist: str,
    tag: str,
    tag_date: datetime,
    pypi_versions: Sequence[str] | None,
    now: datetime,
    threshold_hours: float,
) -> RepoResult:
    """Decide whether ``tag`` reached PyPI.

    ``pypi_versions`` is ``None`` when PyPI has no project named ``dist``
    (an info finding, never an alert). Versions compare as PEP 440 values,
    so ``v1.0`` matches a published ``1.0.0``.
    """
    age_hours = round((now - tag_date).total_seconds() / 3600.0, 1)
    base = dict(
        repo=repo,
        dist=dist,
        tag=tag,
        tag_date=tag_date.isoformat(),
        age_hours=age_hours,
    )
    if pypi_versions is None:
        return RepoResult(
            klass=NO_PYPI, detail=f"no PyPI project named {dist!r}", **base
        )
    latest = select_latest_version(pypi_versions)
    published = set()
    for raw in pypi_versions:
        try:
            published.add(Version(raw))
        except InvalidVersion:
            continue
    tag_version = parse_tag_version(tag)
    if tag_version in published:
        return RepoResult(klass=OK, pypi_latest=latest, **base)
    klass = UNPUBLISHED if age_hours > threshold_hours else PENDING
    detail = f"{tag} not on PyPI (latest {latest or 'none'}), tagged {age_hours:g}h ago"
    return RepoResult(klass=klass, pypi_latest=latest, detail=detail, **base)


# EOF
