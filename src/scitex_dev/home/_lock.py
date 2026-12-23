#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One process at a time may stage and commit in ``~/.scitex``."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

#: Below ``~/.scitex``; ``<pkg>/runtime/`` is never tracked.
LOCK_PATH = Path("dev") / "runtime" / "managed-home.lock"


@contextlib.contextmanager
def managed_home_lock(root: Path) -> Iterator[None]:
    """Hold the lock of ``root``, waiting for any other holder.

    The operating system releases it when the holder exits, however it ends.
    """
    path = root / LOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
