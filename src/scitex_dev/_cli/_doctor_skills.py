"""Read-only doctor check: installed skill copies that lag their packages."""

from __future__ import annotations


def check_skill_copies() -> list[dict]:
    """One result per stale skill copy, or a single ok/skip summary."""
    try:
        from .._ecosystem._skills.projection_sync import projection_status

        records = projection_status()
    except Exception as exc:  # noqa: BLE001 - doctor must keep running
        return [
            {"check": "skill copies", "status": "skip", "detail": f"not checked: {exc}"}
        ]
    stale = [r for r in records if r["status"] == "stale"]
    if not stale:
        judged = sum(1 for r in records if r["status"] == "current")
        return [
            {
                "check": "skill copies",
                "status": "ok",
                "detail": f"{judged} installed skill copies match their packages",
            }
        ]
    return [
        {
            "check": f"skill copy {r['owner']}/{r['skill']}",
            "status": "fail",
            "detail": (
                f"stale vs installed {r['owner']} {r['package_version'] or '?'}; "
                "run `scitex-dev dev skills sync`"
            ),
        }
        for r in stale
    ]


__all__ = ["check_skill_copies"]
