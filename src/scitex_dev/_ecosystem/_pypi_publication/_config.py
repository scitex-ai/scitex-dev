#!/usr/bin/env python3
# File: src/scitex_dev/_ecosystem/_pypi_publication/_config.py
"""Configuration: the packaged ``default_config.yaml`` plus a host override."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).with_name("default_config.yaml")
#: Optional per-host override, deep-merged over the default.
HOST_CONFIG_PATH = Path("~/.scitex/dev/pypi-publication-audit.yaml")


@dataclass(frozen=True)
class CardConfig:
    id_prefix: str
    scope: str
    project: str
    status: str
    blocker: str
    created_by: str
    assignee: str
    #: Repository -> agent that owns it. ``assignee`` takes the rest.
    owners: Mapping[str, str] = field(default_factory=dict)

    def owner_of(self, repo: str) -> str:
        return self.owners.get(repo, self.assignee)


@dataclass(frozen=True)
class NotifyConfig:
    profile: str
    dedupe_window_hours: float


@dataclass(frozen=True)
class AuditConfig:
    org: str
    threshold_hours: float
    card: CardConfig
    notify: NotifyConfig
    skip_repos: Mapping[str, str] = field(default_factory=dict)
    dist_overrides: Mapping[str, str] = field(default_factory=dict)
    ignore_tags: Mapping[str, list] = field(default_factory=dict)


def merge_config(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict:
    """Deep-merge ``override`` into ``base``: mappings merge, the rest replaces."""
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = merge_config(out[key], value)
        else:
            out[key] = value
    return out


def build_config(data: Mapping[str, Any]) -> AuditConfig:
    """Typed config from a merged mapping. A missing key is a KeyError, loudly."""
    return AuditConfig(
        org=str(data["org"]),
        threshold_hours=float(data["threshold_hours"]),
        card=CardConfig(
            **{k: str(v) for k, v in data["card"].items() if k != "owners"},
            owners={k: str(v) for k, v in (data["card"].get("owners") or {}).items()},
        ),
        notify=NotifyConfig(
            profile=str(data["notify"]["profile"]),
            dedupe_window_hours=float(data["notify"]["dedupe_window_hours"]),
        ),
        skip_repos=dict(data.get("skip_repos") or {}),
        dist_overrides=dict(data.get("dist_overrides") or {}),
        ignore_tags={k: list(v) for k, v in (data.get("ignore_tags") or {}).items()},
    )


def _read_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as fh:  # stx-allow: config read (yaml)
        return yaml.safe_load(fh) or {}


def load_config(path: Path | None = None) -> AuditConfig:
    """Default config, overridden by ``path`` (explicit) or the host file."""
    data = _read_yaml(DEFAULT_CONFIG_PATH)
    override = Path(path).expanduser() if path else HOST_CONFIG_PATH.expanduser()
    if path and not override.is_file():
        raise FileNotFoundError(f"config file not found: {override}")
    if override.is_file():
        data = merge_config(data, _read_yaml(override))
    return build_config(data)


# EOF
