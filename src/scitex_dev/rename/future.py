"""Where every path ends up after a rename, worked out before anything is moved.

The rename steps move one path after the other. Looking only at what exists
now misses two cases: several sources that get the same name, and files that
meet when one directory is merged into another. :class:`FutureTree` plays the
steps through on a tree in memory and records every meeting as a conflict.
"""

from __future__ import annotations

import filecmp
import os
from pathlib import Path
from typing import Any


def same_content(one: Path, two: Path) -> bool:
    """Whether two paths are interchangeable: equal links or equal files."""
    if one.is_symlink() or two.is_symlink():
        return (
            one.is_symlink()
            and two.is_symlink()
            and os.readlink(one) == os.readlink(two)
        )
    return one.is_file() and two.is_file() and filecmp.cmp(str(one), str(two), False)


class _Node:
    """One file, link or directory; directories read their children on demand."""

    __slots__ = ("_children", "is_dir", "name", "parent", "source")

    def __init__(self, source: Path, name: str, parent: _Node | None, is_dir: bool):
        self.source = source
        self.name = name
        self.parent = parent
        self.is_dir = is_dir
        self._children: dict[str, _Node] | None = None

    @property
    def children(self) -> dict[str, _Node]:
        if self._children is None:
            self._children = {}
            if self.is_dir and self.source.is_dir():
                with os.scandir(self.source) as entries:
                    for entry in entries:
                        self._children[entry.name] = _Node(
                            Path(entry.path),
                            entry.name,
                            self,
                            entry.is_dir(follow_symlinks=False),
                        )
        return self._children

    def path(self) -> Path:
        parts: list[str] = []
        node = self
        while node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return node.source.joinpath(*reversed(parts))


class FutureTree:
    """The directory tree as it will be, starting from what is on disk."""

    def __init__(self, root: Path):
        self.root = root
        self._top = _Node(root, "", None, True)
        self._by_source: dict[Path, _Node | None] = {}
        self._conflicts: dict[str, dict[str, Any]] = {}
        # Links whose target lies outside the tree: nothing there is renamed.
        self.outside_links: list[Path] = []

    @property
    def conflicts(self) -> list[dict[str, Any]]:
        """One entry per path that two different things would need."""
        return list(self._conflicts.values())

    def remember(self, path: Path) -> None:
        """Note what is at *path* now, before the first rename is played."""
        self._by_source[path] = self.current(path)

    def final_path(self, path: Path) -> Path | None:
        """Where a remembered path ends up; None if nothing was there."""
        node = self._by_source.get(path)
        return None if node is None else node.path()

    def current(self, path: Path) -> _Node | None:
        """The node that carries this name at this point of the play."""
        node: _Node | None = self._top
        for part in path.relative_to(self.root).parts:
            node = node.children.get(part) if node is not None else None
        return node

    def _conflict(self, kind: str, node: _Node, taken: _Node) -> None:
        path = str(taken.path())
        entry = self._conflicts.setdefault(
            path, {"type": kind, "path": path, "sources": []}
        )
        found = {*entry["sources"], str(node.source), str(taken.source)}
        entry["sources"] = sorted(found)

    @staticmethod
    def _place(node: _Node, parent: _Node, name: str) -> None:
        if node.parent is not None:
            del node.parent.children[node.name]
        node.parent, node.name = parent, name
        parent.children[name] = node

    def _directory(self, path: Path) -> _Node:
        """The directory node at *path*, made if a rename step would make it."""
        node = self._top
        for part in path.relative_to(self.root).parts:
            child = node.children.get(part)
            if child is None:
                child = _Node(node.path() / part, part, node, True)
                child._children = {}
                node.children[part] = child
            node = child
        return node

    def rename(self, node: _Node, name: str, kind: str) -> None:
        """Give a file or link a new name within its directory."""
        parent = node.parent
        taken = parent.children.get(name)
        if taken is node:
            return
        if taken is not None:
            self._conflict(kind, node, taken)
            return
        self._place(node, parent, name)

    def move_directory(self, node: _Node, new_path: Path) -> None:
        """Move a directory; an existing directory takes in its children."""
        if new_path == node.path():
            return
        parent = self._directory(new_path.parent)
        above: _Node | None = parent
        while above is not None:
            if above is node:
                self._conflict("file", node, node)
                return
            above = above.parent
        taken = parent.children.get(new_path.name)
        if taken is None:
            self._place(node, parent, new_path.name)
        elif taken.is_dir:
            self._merge(node, taken)
        else:
            self._conflict("file", node, taken)

    def _merge(self, node: _Node, into: _Node) -> None:
        for name, child in list(node.children.items()):
            taken = into.children.get(name)
            if taken is None:
                self._place(child, into, name)
            elif child.is_dir and taken.is_dir:
                self._merge(child, taken)
            elif child.is_dir or taken.is_dir:
                self._conflict("file", child, taken)
            elif same_content(child.source, taken.source):
                del node.children[name]
                child.parent, child.name = into, name
            else:
                self._conflict("file", child, taken)
        if not node.children and node.parent is not None:
            del node.parent.children[node.name]
            node.parent, node.name = into.parent, into.name


# EOF
