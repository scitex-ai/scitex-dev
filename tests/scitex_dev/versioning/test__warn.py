#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The every-invocation warning: speak on STALE and ONLY on STALE.

Driven through the real cache file and real env vars — the same seams
production uses. ``warn_if_stale`` writes to an injected stream so output is
captured without touching sys.stderr.
"""

from __future__ import annotations

import io
import time
from importlib.metadata import version
from pathlib import Path

import scitex_dev
from scitex_dev.versioning._cache import write_cache
from scitex_dev.versioning._config import VersioningConfig
from scitex_dev.versioning._model import Currency, Finding, Report
from scitex_dev.versioning._warn import EXIT_STALE, emit_once, warn_if_stale

CFG = VersioningConfig(dist="scitex-dev")


def _write(path, state, at=None):
    report = Report(
        findings=(
            Finding(
                check="install-currency",
                state=state,
                summary="installed 0.29.0 is BEHIND PyPI 0.31.0",
                remedy="python -m pip install -U 'scitex-dev==0.31.0'",
            ),
        ),
        generated_at=time.time() if at is None else at,
    )
    write_cache(CFG, report, path)
    return path


def test_stale_cache_warns_on_stream(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert "BEHIND PyPI 0.31.0" in out.getvalue()


def test_warning_names_the_fix_command(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert "pip install -U 'scitex-dev==0.31.0'" in out.getvalue()


def test_fresh_cache_says_nothing(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.FRESH)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert out.getvalue() == ""


def test_unknown_cache_says_nothing(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.UNKNOWN)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert out.getvalue() == ""


def test_missing_cache_says_nothing(tmp_path, env):
    # Arrange
    env(CFG.env_cache, str(tmp_path / "absent.json"))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert out.getvalue() == ""


def test_corrupt_cache_exits_zero(tmp_path, env):
    # Arrange
    cache = tmp_path / "f.json"
    cache.write_text("}{ not json at all")
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    code = warn_if_stale(CFG, stream=out)
    # Assert
    assert code == 0


def test_quiet_env_silences_the_warning(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, "1")
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert out.getvalue() == ""


def test_warn_severity_exits_zero(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    code = warn_if_stale(CFG, stream=out)
    # Assert
    assert code == 0


def test_error_severity_returns_stale_exit_code(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, "error")
    out = io.StringIO()
    # Act
    code = warn_if_stale(CFG, stream=out)
    # Assert
    assert code == EXIT_STALE


def test_error_severity_still_silent_when_unknown(tmp_path, env):
    # Arrange
    env(CFG.env_cache, str(tmp_path / "absent.json"))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, "error")
    out = io.StringIO()
    # Act
    code = warn_if_stale(CFG, stream=out)
    # Assert
    assert code == 0


def test_bad_severity_falls_back_to_warn(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, "erorr")
    out = io.StringIO()
    # Act
    code = warn_if_stale(CFG, stream=out)
    # Assert
    assert code == 0


def test_expired_cache_says_nothing(tmp_path, env):
    # Arrange — 30 days old, far past any TTL.
    cache = _write(tmp_path / "f.json", Currency.STALE, at=time.time() - 30 * 86_400)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    # Act
    warn_if_stale(CFG, stream=out)
    # Assert
    assert out.getvalue() == ""


def test_emit_once_is_silent_on_second_call(tmp_path, env):
    # Arrange
    cache = _write(tmp_path / "f.json", Currency.STALE)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    env("_" + CFG.env_prefix + "_EMITTED", None)
    emit_once._seen = set()  # reset the in-process guard for a clean run
    first = io.StringIO()
    second = io.StringIO()
    emit_once(CFG, stream=first)
    # Act
    emit_once(CFG, stream=second)
    # Assert
    assert second.getvalue() == ""


def _speak(tmp_path, env, *, check="install-currency", **data) -> str:
    """What the warning says about one STALE finding with this evidence."""
    finding = Finding(
        check=check, state=Currency.STALE, summary="THE FINDING", data=data
    )
    cache = tmp_path / "f.json"
    write_cache(CFG, Report(findings=(finding,), generated_at=time.time()), cache)
    env(CFG.env_cache, str(cache))
    env(CFG.env_quiet, None)
    env(CFG.env_severity, None)
    out = io.StringIO()
    warn_if_stale(CFG, stream=out)
    return out.getvalue()


def test_a_finding_about_this_install_speaks(tmp_path, env):
    # Arrange
    origin = scitex_dev.__file__
    # Act
    said = _speak(tmp_path, env, origin=origin)
    # Assert
    assert "THE FINDING" in said


def test_a_finding_about_another_install_is_silent(tmp_path, env):
    # Arrange
    other = tmp_path / "other-venv" / "scitex_dev" / "__init__.py"
    # Act
    said = _speak(tmp_path, env, origin=str(other))
    # Assert
    assert said == ""


def test_this_install_reached_through_a_link_speaks(tmp_path, env):
    # Arrange
    link = tmp_path / "linked"
    link.symlink_to(Path(scitex_dev.__file__).parent)
    # Act
    said = _speak(tmp_path, env, origin=str(link / "__init__.py"))
    # Assert
    assert "THE FINDING" in said


def test_a_checkout_is_recognised_by_its_root(tmp_path, env):
    # Arrange
    root = Path(scitex_dev.__file__).parent.parent
    # Act
    said = _speak(tmp_path, env, origin=str(root), install_kind="editable")
    # Assert
    assert "THE FINDING" in said


def test_an_answer_from_before_the_upgrade_is_silent(tmp_path, env):
    # Arrange
    data = {"install_kind": "wheel", "installed": "0.0.1"}
    # Act
    said = _speak(tmp_path, env, origin=scitex_dev.__file__, **data)
    # Assert
    assert said == ""


def test_an_answer_about_the_present_version_speaks(tmp_path, env):
    # Arrange
    data = {"install_kind": "wheel", "installed": version("scitex-dev")}
    # Act
    said = _speak(tmp_path, env, origin=scitex_dev.__file__, **data)
    # Assert
    assert "THE FINDING" in said


def test_a_finding_about_the_published_package_speaks_everywhere(tmp_path, env):
    # Arrange
    other = tmp_path / "other-venv" / "scitex_dev" / "__init__.py"
    # Act
    said = _speak(tmp_path, env, check="ghost-tag", origin=str(other))
    # Assert
    assert "THE FINDING" in said


# EOF
