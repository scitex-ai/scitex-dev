#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Import a package and read its names when some of them load on demand.

A package may import a submodule only when its name is read. If that submodule
needs an optional dependency which is not installed, reading the name raises
``ImportError``. Such a name is left out, together with the reason. An import of
something inside the package ITSELF that fails is a defect and raises.
"""

from __future__ import annotations

import importlib
from types import ModuleType
from typing import Any, Iterable, Iterator, Optional

import scitex_logging as slogging

logger = slogging.getLogger(__name__)


def _chain(error: Optional[BaseException]) -> Iterator[BaseException]:
    """The error, and those that led to it."""
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__


def is_own_import_failure(error: BaseException, package: str) -> bool:
    """Whether *error* comes from an import of something inside *package*.

    ``ImportError.name`` is the module that is missing or lacks the name. A
    message such as "requires Django, install ..." has none, so the errors that
    led to it are looked at too.
    """
    top = package.partition(".")[0]
    return any(
        isinstance(e, ImportError) and (e.name or "").partition(".")[0] == top
        for e in _chain(error)
    )


def import_or_none(module_name: str) -> Optional[ModuleType]:
    """Import *module_name*; None if it, or a dependency of it, is not installed.

    A missing dependency is logged as a warning.

    Raises
    ------
    ImportError
        If the module exists, but an import inside its own package fails.
    """
    try:
        return importlib.import_module(module_name)
    except ImportError as error:
        absent = isinstance(
            error, ModuleNotFoundError
        ) and f"{module_name}.".startswith(f"{error.name}.")
        if absent:
            logger.debug("%s is not installed", module_name)
        elif is_own_import_failure(error, module_name):
            raise
        else:
            logger.warning("Cannot import %s: %s", module_name, error)
        return None


def load_members(
    module: ModuleType, names: Iterable[str], package: str
) -> tuple[dict[str, Any], dict[str, str]]:
    """Read *names* from *module*, which is looked at on behalf of *package*.

    Returns
    -------
    tuple of dict
        The members, and the names that were left out with the reason.

    Raises
    ------
    ImportError, AttributeError
        If an import of something inside *package* fails.
    """
    members: dict[str, Any] = {}
    left_out: dict[str, str] = {}
    for name in names:
        try:
            members[name] = getattr(module, name)
        except Exception as error:  # a name that loads on demand can fail in any way
            if is_own_import_failure(error, package):
                raise
            left_out[name] = " ".join(f"{type(error).__name__}: {error}".split())
    return members, left_out


# EOF
