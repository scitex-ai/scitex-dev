"""Play a rename through in memory, in the order the real steps have."""

from __future__ import annotations

import os
from pathlib import Path

from .config import RenameConfig
from .filters import find_matching_files, should_exclude_path
from .future import FutureTree
from .steps import (
    _contains,
    _iter_paths,
    _replace,
    _should_skip,
    directories_to_rename,
    new_directory_path,
    target_inside,
)


def plan_rename(config: RenameConfig, directory: str) -> FutureTree:
    """The tree after the rename, with every conflict on the way. Reads only."""
    root = Path(directory)
    tree = FutureTree(root)
    links = [
        path
        for path in _iter_paths(root, config)
        if path.is_symlink() and not should_exclude_path(path, config, root)
    ]
    files = find_matching_files(directory, config)
    directories = directories_to_rename(root, config)

    for link in links:
        target = os.readlink(link)
        if not _contains(target, config):
            continue
        inside = target_inside(link, target, root)
        if inside is None:
            tree.outside_links.append(link)
            continue
        tree.remember(link)
        tree.remember(inside)

    for prefix, kind, paths in (("sn", "symlink", links), ("f", "file", files)):
        named = [path for path in paths if _contains(path.name, config)]
        for idx, path in enumerate(named):
            node = tree.current(path)
            if node is None or _should_skip(f"{prefix}-{idx:03d}", config.skip_ids):
                continue
            tree.rename(node, _replace(path.name, config), kind)

    for idx, path in enumerate(directories):
        node = tree.current(path)
        if node is None or _should_skip(f"d-{idx:03d}", config.skip_ids):
            continue
        tree.move_directory(node, new_directory_path(path, root, config))
    return tree


# EOF
