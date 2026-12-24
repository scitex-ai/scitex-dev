"""The packages of the ecosystem and their newest releases on PyPI."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from .. import _release_tester
from .._ecosystem._registry import ECOSYSTEM

INDEX = "https://pypi.org/pypi"


@dataclass(frozen=True)
class Release:
    package: str
    module: str
    version: str
    uploaded: datetime

    @property
    def requirement(self):
        """With the extras that the release tester installs, so that most imports work."""
        extras = _extras().get(self.package) or {}
        extras = ",".join(extras.get("extras") or [])
        return f"{self.package}{f'[{extras}]' if extras else ''}=={self.version}"


def _extras():
    plan = Path(_release_tester.__file__).with_name("seams.yaml")
    return yaml.safe_load(plan.read_text())["packages"]


def ecosystem_packages():
    """PyPI name -> import name of every package that is still maintained."""
    return {
        info["pypi_name"]: info["import_name"]
        for info in ECOSYSTEM.values()
        if not info.get("archived")
    }


def newest_release(package, module, index=INDEX):
    """The newest release, or None when PyPI does not know the package."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{index}/{package}/json", timeout=30) as page:
                found = json.load(page)
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if attempt == 2:
                raise
        except OSError:
            if attempt == 2:
                raise
        time.sleep(2 * attempt)
    if not found["urls"]:  # every file was withdrawn
        return None
    uploaded = min(u["upload_time_iso_8601"] for u in found["urls"])
    uploaded = datetime.fromisoformat(uploaded.replace("Z", "+00:00"))
    return Release(package, module, found["info"]["version"], uploaded)


def newest_releases(packages, index=INDEX):
    """(releases, names that are not on PyPI, name -> error)."""
    releases, absent, errors = [], [], {}

    def ask(item):
        try:
            return item[0], newest_release(*item, index), None
        except (OSError, ValueError, KeyError) as error:
            return item[0], None, f"{type(error).__name__}: {error}"

    with ThreadPoolExecutor(4) as pool:
        for package, release, error in pool.map(ask, packages.items()):
            if error:
                errors[package] = error
            elif release:
                releases.append(release)
            else:
                absent.append(package)
    return releases, absent, errors
