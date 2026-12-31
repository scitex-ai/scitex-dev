#!/usr/bin/env python3
"""Complete a machine's private ``hosts.yaml`` from the packaged list.

The packaged list is leaving the package, because machine names and LAN
addresses do not belong in a public wheel. A machine keeps them only if its
own file holds them, and files written by earlier versions do not: they lack
the addresses, and old ones lack whole machines. This fills those gaps.

It only ADDS. A value that is present stays, an explicit ``null`` included,
and so do comments and order, because lines are inserted into the text rather
than the document being written anew. The result is parsed again and compared
with the original before anything reaches the disk. The file ends up readable
by its owner only.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .._core.errors import ErrorCode
from ._registry import HostRegistryError
from ._seed import _DEFAULT_HOSTS_YAML, FLEET_REQUESTED_ADDRESSES

_PRIVATE_MODE = 0o600


@dataclass(frozen=True)
class FillReport:
    """What a ``hosts.yaml`` held and lacked. Names only, never values."""

    path: str
    existed: bool
    mode: str | None
    held: tuple[str, ...]
    missing_hosts: tuple[str, ...]
    missing_fields: tuple[str, ...]
    kept_different: tuple[str, ...]
    written: bool

    @property
    def complete(self) -> bool:
        """Whether the file now holds the whole list, readable by its owner only."""
        gaps = self.missing_hosts or self.missing_fields
        return self.written or (not gaps and self.mode == f"{_PRIVATE_MODE:o}")

    def to_dict(self) -> dict:
        """Return the report as plain data, the verdict included."""
        return {**asdict(self), "complete": self.complete}


def packaged_hosts() -> dict[str, dict]:
    """Every packaged machine with every packaged field, addresses included."""
    import yaml

    hosts = yaml.safe_load(_DEFAULT_HOSTS_YAML)["hosts"]
    for name, address in FLEET_REQUESTED_ADDRESSES.items():
        hosts[name].setdefault("requested_address", address)
    return hosts


def _refuse(path: Path, reason: str) -> HostRegistryError:
    return HostRegistryError(
        f"{path}: {reason}. Nothing was changed.",
        code=ErrorCode.VALIDATION,
        remediation=(
            "Write the file as indented blocks (`hosts:`, then one block per "
            "machine), or move it aside to have a complete one written."
        ),
    )


def _is_block(node) -> bool:
    import yaml

    return isinstance(node, yaml.MappingNode) and not node.flow_style


def _hosts_node(text: str, path: Path):
    import yaml

    try:
        root = yaml.compose(text)
    except yaml.YAMLError as exc:
        raise _refuse(path, f"invalid YAML ({exc})") from exc
    node = None
    if _is_block(root):
        node = next((v for k, v in root.value if k.value == "hosts"), None)
    if not _is_block(node) or not all(_is_block(v) for _, v in node.value):
        raise _refuse(path, "`hosts:` is not a block of machine blocks")
    return node


def _missing_fields(record: dict, fields: dict, free_aliases: list[str]) -> dict:
    missing = {k: v for k, v in fields.items() if k not in record and k != "aliases"}
    if free_aliases and "aliases" not in record:
        missing["aliases"] = free_aliases
    return missing


def _plan(present: dict, packaged: dict) -> tuple[dict, dict, list[str]]:
    """Split the packaged list into new machines, new fields and differences."""
    owner = {
        alias: name
        for name, record in present.items()
        for alias in record.get("aliases") or []
    }
    taken = set(present) | set(owner)
    new_hosts: dict[str, dict] = {}
    new_fields: dict[str, dict] = {}
    different: list[str] = []
    for name, fields in packaged.items():
        # A name that already identifies a machine here must keep doing so.
        free = [a for a in fields.get("aliases") or [] if a not in taken]
        own_name = name if name in present else owner.get(name)
        if own_name is None:
            new_hosts[name] = _missing_fields({}, fields, free)
            continue
        record = present[own_name]
        missing = _missing_fields(record, fields, free)
        if missing:
            new_fields[own_name] = missing
        different += [
            f"{own_name}.{k}" for k, v in fields.items() if record.get(k, v) != v
        ]
    return new_hosts, new_fields, different


def _insert(text: str, node, new_hosts: dict, new_fields: dict) -> str:
    """Put the additions into the text, above the first entry of their block."""
    insertions: dict[int, list[str]] = {}

    def add(mark, lines: list[str]) -> None:
        pad = " " * mark.column
        insertions.setdefault(mark.line, []).extend(f"{pad}{x}\n" for x in lines)

    for name, fields in new_hosts.items():
        body = [f"  {k}: {json.dumps(v)}" for k, v in fields.items()]
        add(node.start_mark, [f"{name}:", *body])
    for key, value in node.value:
        fields = new_fields.get(key.value, {})
        add(value.start_mark, [f"{k}: {json.dumps(v)}" for k, v in fields.items()])

    out: list[str] = []
    for number, line in enumerate(text.splitlines(keepends=True)):
        out += insertions.get(number, [])
        out.append(line)
    return "".join(out)


def _check_only_additions(before: dict, filled: str, path: Path) -> None:
    import yaml

    from ._parse import _parse_host_record

    try:
        after = yaml.safe_load(filled)
    except yaml.YAMLError as exc:
        raise _refuse(path, f"the additions do not fit its layout ({exc})") from exc
    absent = object()
    hosts = after["hosts"]
    others_kept = {**after, "hosts": None} == {**before, "hosts": None}
    if not others_kept or any(
        hosts.get(name, {}).get(key, absent) != value
        for name, record in before["hosts"].items()
        for key, value in record.items()
    ):
        raise _refuse(path, "the additions would change existing entries")
    for name, record in hosts.items():
        _parse_host_record(name, record, hosts_path=path)


def _write_private(path: Path, text: str) -> None:
    """Replace the file in one step, so that no reader sees half of it."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp creates the file with mode 0600.
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(name, target)
    except BaseException:
        os.unlink(name)
        raise


def fill_hosts_yaml(
    path: str | Path, *, packaged: dict[str, dict] | None = None, write: bool = False
) -> FillReport:
    """Say what ``path`` holds and lacks; with ``write``, add what it lacks.

    Raises :class:`HostRegistryError`, with the file untouched, when it cannot
    be extended safely.
    """
    import yaml

    path = Path(path).expanduser()
    packaged = packaged_hosts() if packaged is None else packaged
    try:
        existed = path.exists()
        text = path.read_text(encoding="utf-8") if existed else _DEFAULT_HOSTS_YAML
        mode = f"{stat.S_IMODE(path.stat().st_mode):o}" if existed else None
        node = _hosts_node(text, path)
        before = yaml.safe_load(text)
        new_hosts, new_fields, different = _plan(before["hosts"], packaged)
        filled = _insert(text, node, new_hosts, new_fields)
        _check_only_additions(before, filled, path)
        if write and (filled != text or not existed):
            _write_private(path, filled)
        elif write:
            path.chmod(_PRIVATE_MODE)
    except OSError as exc:
        raise _refuse(path, f"cannot read or write it ({exc})") from exc
    if not existed:
        new_hosts, new_fields, different = packaged, {}, []
    return FillReport(
        path=str(path),
        existed=existed,
        mode=mode,
        held=tuple(before["hosts"]) if existed else (),
        missing_hosts=tuple(new_hosts),
        missing_fields=tuple(f"{n}.{k}" for n, r in new_fields.items() for k in r),
        kept_different=tuple(different),
        written=write,
    )


__all__ = ["FillReport", "fill_hosts_yaml", "packaged_hosts"]

# EOF
