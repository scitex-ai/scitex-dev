#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Carry the protection that is set today into the body of the next PUT.

GitHub's ``PUT .../protection`` replaces the whole rule: a field sent as null
or left out is switched off. What GET answers has another shape than what PUT
takes (objects instead of logins and slugs, ``{"enabled": bool}`` instead of a
bool); the functions here translate it. They only compute; they never call
GitHub.
"""

from __future__ import annotations

from typing import Any, Optional

#: Switches the policy has no opinion on.
_UNRULED_SWITCHES = (
    "block_creations",
    "required_conversation_resolution",
    "lock_branch",
    "allow_fork_syncing",
)
#: Switches the full policy decides, but the minimal baseline does not.
_POLICY_SWITCHES = ("enforce_admins", "required_linear_history")
_REVIEW_FIELDS = (
    "dismiss_stale_reviews",
    "require_code_owner_reviews",
    "required_approving_review_count",
    "require_last_push_approval",
)


def _actors(found: dict) -> dict[str, list[str]]:
    """Users by login, teams and apps by slug, as PUT wants them."""
    keys = (("users", "login"), ("teams", "slug"), ("apps", "slug"))
    return {kind: [a[key] for a in found.get(kind) or []] for kind, key in keys}


def _required_checks(wanted: Optional[dict], current: dict) -> Optional[dict]:
    """The required checks to send, or ``None`` when there are none.

    The names come from ``wanted``, or from ``current`` when it has none. A
    check tied to one GitHub App today stays tied: by name alone, any app
    could report it green. GitHub takes ``checks`` or ``contexts``, not both.
    """
    found = current.get("required_status_checks") or {}
    apps = {c["context"]: c.get("app_id") for c in found.get("checks") or []}
    names = (wanted or {}).get("contexts")
    strict = bool((wanted if names else found).get("strict"))
    names = names or found.get("contexts") or list(apps)
    if not names:
        return wanted
    if all(apps.get(name) is None for name in names):
        return {"strict": strict, "contexts": names}
    checks: list[dict[str, Any]] = []
    for name in names:
        check: dict[str, Any] = {"context": name}
        if name in apps:
            # -1 says "any app"; without app_id GitHub would pick one.
            check["app_id"] = -1 if apps[name] is None else apps[name]
        checks.append(check)
    return {"strict": strict, "checks": checks}


def _reviews(current: dict) -> Optional[dict]:
    """The review rules set today, or ``None`` when there are none."""
    found = current.get("required_pull_request_reviews")
    if found is None:
        return None
    kept: dict[str, Any] = {k: found[k] for k in _REVIEW_FIELDS if k in found}
    for group in ("dismissal_restrictions", "bypass_pull_request_allowances"):
        if group in found:
            kept[group] = _actors(found[group])
    return kept


def keep_current(body: dict, current: dict, *, keep_switches: bool) -> dict:
    """``body`` plus what ``current`` (the GET answer) has and it would remove.

    Required checks of ``body`` win when it names any; an empty or missing
    list never replaces an existing one, and a check keeps the GitHub App it
    is tied to. With ``keep_switches`` also
    ``enforce_admins`` and the linear history stay on: the minimal baseline
    must not weaken a stronger rule.
    """
    merged = dict(body)
    merged["required_status_checks"] = _required_checks(
        body["required_status_checks"], current
    )
    merged["required_pull_request_reviews"] = _reviews(current)
    restrictions = current.get("restrictions")
    merged["restrictions"] = None if restrictions is None else _actors(restrictions)
    switches = _UNRULED_SWITCHES + (_POLICY_SWITCHES if keep_switches else ())
    for name in switches:
        if (current.get(name) or {}).get("enabled"):
            merged[name] = True
    return merged


__all__ = ["keep_current"]
