#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File: scitex_dev/_core/_test_execution_plugin.py

"""Auto-loaded pytest guard enforcing a package's test-execution recipe.

Registered as a ``pytest11`` plugin (see pyproject) so it loads automatically
in ANY environment where scitex-dev is installed — no per-package conftest
wiring. At collection start it discovers the recipe governing the checkout
under test (``discover_recipe``) and, if that recipe mandates remote execution
while we are running locally, aborts with an actionable ``UsageError``.

Stays INERT by default: the default mode is ``local`` and a package with no
recipe resolves to that default, so scitex-dev's own CI (and every other
package that has not opted in) is never affected. When the sanctioned remote
sets the recipe's marker env var, the guard also allows the run.

The plugin also takes the values of secret environment variables out of every
report before anything prints or stores it (see ``_report_secrets``).
"""

from __future__ import annotations

import os

from ._report_secrets import clean_report, secret_values
from .test_execution import discover_recipe, guard_message

try:
    from pytest import hookimpl as _hookimpl
except ImportError:  # pragma: no cover - only pytest calls the hooks

    def _hookimpl(**_options):
        return lambda function: function


#: Every secret seen in this run. A test may remove a variable, or its own
#: changes may be undone, before the report that shows the value is written.
_seen: dict[str, str] = {}


def pytest_configure(config) -> None:
    """Fail-fast if this checkout mandates remote tests and we're running local."""
    # `pytest` is declared in the `[all]` extra rather than in core, so this
    # import is guarded: the hook can only run under pytest, but a failure
    # here should still name the extra that provides it instead of raising a
    # bare ModuleNotFoundError (PS-233).
    try:
        import pytest
    except ImportError as e:  # pragma: no cover - pytest invokes this hook
        raise ImportError(
            "pytest is required by the scitex-dev test-execution plugin; "
            "install with: pip install 'scitex-dev[all]'"
        ) from e

    recipe = discover_recipe()
    message = guard_message(recipe)
    if message is not None:
        raise pytest.UsageError(message)
    _seen.update(secret_values(os.environ))


def _clean(outcome) -> None:
    _seen.update(secret_values(os.environ))
    clean_report(outcome.get_result(), _seen)


# Outermost wrappers: they see what every other plugin has added to the report.
@_hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport():
    """Clean the report of a test's setup, call and teardown."""
    _clean((yield))


@_hookimpl(hookwrapper=True, tryfirst=True)
def pytest_make_collect_report():
    """Clean the report of a test file that could not be imported."""
    _clean((yield))


# EOF
