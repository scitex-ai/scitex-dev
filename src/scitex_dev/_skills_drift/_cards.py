"""One card on the scitex-cards board for the maintainer of a package with findings."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import yaml

from .._ecosystem._pypi_publication._cards import OPEN_STATUSES
from ._reader import AGENT
from ._report import WORST, count_kinds, title

PREFIX = "skills-drift"


def maintainer_of(package, results):
    """The agent that gets the card: named like the package unless ``maintainers.yaml`` in
    the result folder (package: agent) says something else."""
    file = results / "maintainers.yaml"
    named = yaml.safe_load(file.read_text()) if file.is_file() else None
    return (named or {}).get(package, package)


def write_card(store, package, version, findings, folder, maintainer):
    """Create the card, or renew the one that is still open. Return its id."""
    prefix = f"{PREFIX}-{package}-"
    counts = ", ".join(f"{n} {kind}" for kind, n in count_kinds(findings).items())
    worst = [
        f"{number}. {f['kind']}, `{f['page']}`: {f['why']}"
        for number, f in enumerate(findings[:WORST], 1)
    ]
    where = f"All findings, on {os.uname().nodename}: {folder}/findings.json"
    fields = {
        "title": title(package, version, findings),
        "task": (
            f"Compare each finding with the code of {package}. Page wrong: correct the "
            "page. Code wrong: correct the code. Finding wrong: say so in a comment."
        ),
        "note": "\n".join([f"By kind: {counts}.", "", *worst, "", where]),
        "goal": f"The skill pages of {package} say what its code does",
        "last_activity": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    for card in store.list_by_prefix(prefix):
        if card.get("repo") == package and card.get("status") in OPEN_STATUSES:
            store.update(card["id"], **fields)
            return card["id"]
    card_id = prefix + re.sub(r"[^a-z0-9]+", "-", version.lower())
    if store.get(card_id):  # closed by its owner: the same version is no news
        return card_id
    store.add(
        id=card_id,
        status="deferred",
        kind="task",
        project=package,
        repo=package,
        scope=f"agent:{maintainer}",
        assignee=maintainer,
        agent=maintainer,
        created_by=AGENT,
        **fields,
    )
    return card_id
