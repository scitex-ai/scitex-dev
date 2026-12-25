#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Idempotent BEGIN/END managed-block crontab editing for ecosystem jobs.

The legacy ``scitex-dev cron`` CLI manages *individual* lines tagged
``# scitex-dev cron: <name>`` (see ``_cli/cron/_crontab.py``). The
federated ``ecosystem cron`` surface instead manages a single contiguous
*block* delimited by sentinel comments::

    # >>> scitex-dev-ecosystem (managed; do not edit) >>>
    <schedule> <command>   # scitex-dev-ecosystem: <name>
    ...
    # <<< scitex-dev-ecosystem <<<

Re-running ``install`` replaces the whole block in place, so jobs are
never duplicated. Lines outside the block are preserved verbatim.

Crontab read/write reuses the well-tested helpers from
``_cli.cron._crontab`` (``read_crontab`` / ``write_crontab``), keeping a
single subprocess path.
"""

from __future__ import annotations

from .. import jobs as _jobs

BLOCK_BEGIN = "# >>> scitex-dev-ecosystem (managed; do not edit) >>>"
BLOCK_END = "# <<< scitex-dev-ecosystem <<<"
LINE_MARKER_PREFIX = "# scitex-dev-ecosystem: "


def _line_marker(name: str) -> str:
    return f"{LINE_MARKER_PREFIX}{name}"


def ends_with_marker(line: str, marker: str) -> bool:
    """Does ``line`` carry exactly this ``marker``, with the whole job name?

    ``endswith``, not ``in``: the marker of ``one`` is also a part of the
    marker of ``one-b``. Shared with the single lines of ``_cli.cron``.
    """
    return line.rstrip().endswith(marker)


def _is_line_of(line: str, name: str) -> bool:
    """Is ``line`` the managed line of the job ``name``?"""
    return ends_with_marker(line, _line_marker(name))


def build_cron_line(job: _jobs.JobSpec) -> str:
    """Build one managed crontab line for a cron-kind ``job``."""
    if "\n" in job.command:
        raise ValueError("cron command must not contain newlines")
    return f"{job.schedule} {job.command} {_line_marker(job.name)}"


def render_block(jobs: list[_jobs.JobSpec]) -> str:
    """Render the full BEGIN..END managed block for ``jobs`` (no trailing NL)."""
    lines = [BLOCK_BEGIN]
    for job in jobs:
        lines.append(build_cron_line(job))
    lines.append(BLOCK_END)
    return "\n".join(lines)


class DamagedBlockError(RuntimeError):
    """The managed block has no END line, or there is a second BEGIN line."""


def _check_block(text: str) -> None:
    """Raise :class:`DamagedBlockError` unless the block has clear borders."""
    lines = [line.strip() for line in text.splitlines()]
    begins = lines.count(BLOCK_BEGIN)
    if begins > 1:
        problem = f"has {begins} BEGIN lines ({BLOCK_BEGIN!r})"
    elif begins and BLOCK_END not in lines[lines.index(BLOCK_BEGIN) :]:
        problem = f"has no END line ({BLOCK_END!r})"
    else:
        return
    raise DamagedBlockError(
        f"the managed block in the crontab {problem}, so it is unclear which "
        "lines are yours; the crontab was not changed. "
        "Repair the block with `crontab -e` and run this again."
    )


def strip_block(text: str) -> str:
    """Return ``text`` with any existing managed block removed.

    Raises :class:`DamagedBlockError` when it is unclear where the block
    ends: the lines below BEGIN may then be the user's own.
    """
    _check_block(text)
    out: list[str] = []
    in_block = False
    for line in text.splitlines():
        if line.strip() == BLOCK_BEGIN:
            in_block = True
            continue
        if in_block:
            if line.strip() == BLOCK_END:
                in_block = False
            continue
        out.append(line)
    new = "\n".join(out).rstrip("\n")
    return new


def upsert_block(text: str, jobs: list[_jobs.JobSpec]) -> str:
    """Return ``text`` with the managed block replaced/appended.

    Idempotent: an existing block is stripped first, so re-running with
    the same ``jobs`` yields identical output (no duplicate lines).
    Passing an empty ``jobs`` list removes the block entirely.
    """
    base = strip_block(text)
    if not jobs:
        return (base + "\n") if base else ""
    block = render_block(jobs)
    if base:
        return base + "\n" + block + "\n"
    return block + "\n"


def upsert_line(text: str, job: _jobs.JobSpec) -> str:
    """Return ``text`` with only the managed line of ``job`` replaced or added.

    Every other line, managed or not, stays as it is. Without a managed
    block, one with this single line is appended.
    """
    _check_block(text)
    lines = text.splitlines()
    begin = next((i for i, ln in enumerate(lines) if ln.strip() == BLOCK_BEGIN), None)
    if begin is None:
        return upsert_block(text, [job])
    end = next(i for i in range(begin, len(lines)) if lines[i].strip() == BLOCK_END)
    new_line = build_cron_line(job)
    block: list[str] = []
    for line in [*lines[begin + 1 : end], new_line]:
        if not _is_line_of(line, job.name):
            block.append(line)
        elif new_line not in block:
            block.append(new_line)
    return "\n".join(lines[: begin + 1] + block + lines[end:]) + "\n"


def remove_line(text: str, name: str) -> tuple[str, int]:
    """Remove a single managed line by ``name`` from within the block.

    Returns ``(new_text, removed_count)``. If removing the line empties
    the block, the BEGIN/END markers are dropped too.
    """
    kept: list[str] = []
    removed = 0
    for line in text.splitlines():
        if _is_line_of(line, name):
            removed += 1
            continue
        kept.append(line)
    new = "\n".join(kept)
    # If the block is now empty (BEGIN immediately followed by END),
    # collapse the markers away.
    new = _drop_empty_block(new)
    if text.endswith("\n") and new:
        new += "\n"
    return new, removed


#: Prefix that parks a managed line without deleting it. A disabled job
#: must stay VISIBLE — an operator who cannot see the line they turned off
#: reinstalls it, which is how a second supervisor appears.
DISABLED_PREFIX = "#DISABLED "


def set_line_enabled(text: str, name: str, enabled: bool) -> tuple[str, int]:
    """Comment/uncomment the managed line ``name``. Returns ``(text, hits)``.

    ``enabled=False`` prefixes the line with :data:`DISABLED_PREFIX`;
    ``enabled=True`` strips it. Both are idempotent — re-disabling an
    already-disabled line changes nothing and still counts as a hit, so a
    caller never has to ask "was it already off?" before acting.

    Commenting rather than removing is the point: ``uninstall`` deletes,
    ``disable`` parks. The schedule, command and marker survive verbatim,
    so ``enable`` restores exactly what was there instead of re-deriving it
    from a JobSpec that may since have changed.
    """
    out: list[str] = []
    hits = 0
    for line in text.splitlines():
        stripped = line.lstrip()
        is_disabled = stripped.startswith(DISABLED_PREFIX)
        body = stripped[len(DISABLED_PREFIX) :] if is_disabled else line
        if not _is_line_of(body, name):
            out.append(line)
            continue
        hits += 1
        out.append(body if enabled else DISABLED_PREFIX + body)
    new = "\n".join(out)
    if text.endswith("\n") and new:
        new += "\n"
    return new, hits


def is_line_enabled(text: str, name: str) -> bool | None:
    """Is the managed line ``name`` live? ``None`` when it is not present.

    Three states, kept apart deliberately: enabled, disabled, and ABSENT.
    Collapsing "absent" into "disabled" would let ``list`` report a job as
    merely paused when it was never installed at all.
    """
    for line in text.splitlines():
        stripped = line.lstrip()
        is_disabled = stripped.startswith(DISABLED_PREFIX)
        body = stripped[len(DISABLED_PREFIX) :] if is_disabled else line
        if not _is_line_of(body, name):
            continue
        return not is_disabled
    return None


def _drop_empty_block(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        if (
            lines[i].strip() == BLOCK_BEGIN
            and i + 1 < len(lines)
            and lines[i + 1].strip() == BLOCK_END
        ):
            i += 2
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out).rstrip("\n")


# EOF
