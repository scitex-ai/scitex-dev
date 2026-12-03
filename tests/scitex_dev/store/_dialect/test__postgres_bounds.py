#!/usr/bin/env python3
"""The open-deadline resolution: explicit wins, then the env var, then 60 s.

The deadline's EFFECT (a stalled statement is cancelled) is tested against a
real server in ``tests/scitex_dev/store/test__open.py``; this file pins only
how the number is chosen and that "no deadline" cannot be asked for.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from scitex_dev.store._dialect._postgres_bounds import (
    OPEN_TIMEOUT_ENV,
    store_open_timeout_s,
)


@pytest.fixture
def open_timeout_env() -> Iterator[None]:
    """Restore the real env var afterwards (real os.environ, no monkeypatch)."""
    saved = os.environ.get(OPEN_TIMEOUT_ENV)
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop(OPEN_TIMEOUT_ENV, None)
        else:
            os.environ[OPEN_TIMEOUT_ENV] = saved


@pytest.mark.parametrize("value", [0, -1])
def test_a_non_positive_open_deadline_is_refused(value):
    # Arrange
    call = store_open_timeout_s
    # Act
    refusal = pytest.raises(ValueError)
    # Assert -- "no deadline" is the hang this exists to rule out
    with refusal:
        call(value)


def test_an_explicit_deadline_wins_over_the_env_var(open_timeout_env):
    # Arrange
    os.environ[OPEN_TIMEOUT_ENV] = "99"
    # Act
    seconds = store_open_timeout_s(3)
    # Assert
    assert seconds == 3.0


def test_the_env_var_sets_the_default_deadline(open_timeout_env):
    # Arrange
    os.environ[OPEN_TIMEOUT_ENV] = "7.5"
    # Act
    seconds = store_open_timeout_s()
    # Assert
    assert seconds == 7.5


def test_the_unset_default_is_sixty_seconds(open_timeout_env):
    # Arrange
    os.environ.pop(OPEN_TIMEOUT_ENV, None)
    # Act
    seconds = store_open_timeout_s()
    # Assert
    assert seconds == 60.0


# EOF
