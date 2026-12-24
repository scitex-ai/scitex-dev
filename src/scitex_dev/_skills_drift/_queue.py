"""What was inspected already, and which packages come next."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path


class State:
    """``inspected.json`` in the result folder. It is never deleted with old results.

    One record per package: ``inspected`` (version), ``at``, ``findings``, ``folder``;
    ``tried`` is the last round that could not finish, ``card`` what became of the card.
    """

    def __init__(self, results):
        self.file = Path(results) / "inspected.json"
        self.packages = json.loads(self.file.read_text()) if self.file.is_file() else {}

    def get(self, package):
        return self.packages.get(package, {})

    def update(self, package, **facts):
        self.packages[package] = {**self.get(package), **facts}
        new = self.file.with_suffix(".new")
        text = json.dumps(self.packages, indent=1, sort_keys=True, ensure_ascii=False)
        new.write_text(text + "\n")
        os.replace(new, self.file)


def read_guide(text):
    """package -> last date, from the rows ``| 24 Dec 2026 | scitex-hpc | ...`` of a page.

    For the first start: rounds that people made before this job had a state of its own.
    """
    dates = {}
    for line in text.splitlines():
        row = re.match(r"\|\s*(\d{1,2} \w{3} \d{4})\s*\|\s*([\w.-]+)\s*\|", line)
        if row:
            date = datetime.strptime(row[1], "%d %b %Y").date()
            dates[row[2]] = max(date, dates.get(row[2], date))
    return dates


def choose(releases, state, guide=None):
    """The releases that nobody inspected, in the order in which they are looked at.

    First the packages released since their last inspection, then those never inspected; in
    both groups the release that waits longest is first. The second place goes to the
    second group, so that daily releases cannot keep a package waiting for ever. What
    could not be finished lately goes behind the others of its group.
    """
    guide = guide or {}
    again, never = [], []
    for release in releases:
        record = state.get(release.package)
        if record.get("inspected"):
            if record["inspected"] != release.version:
                again.append(release)
        elif release.package in guide:
            if (
                release.uploaded.astimezone(timezone.utc).date()
                > guide[release.package]
            ):
                again.append(release)
        else:
            never.append(release)

    def order(release):
        return state.get(release.package).get("tried", ""), release.uploaded

    again.sort(key=order)
    never.sort(key=order)
    return [*again[:1], *never[:1], *again[1:], *never[1:]]
