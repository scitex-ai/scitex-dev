"""Exceptions live in the packaged YAML config, overridable per host."""

import pytest

from scitex_dev._ecosystem._pypi_publication._config import load_config, merge_config


def test_default_config_carries_the_exceptions_not_code():
    # Arrange
    expected = (True, 24.0, "ops", "org-ci")
    # Act
    cfg = load_config()
    # Assert
    assert (
        "hermes-agent" in cfg.skip_repos,
        cfg.threshold_hours,
        cfg.notify.profile,
        cfg.card.scope,
    ) == expected


def test_host_override_merges_over_the_default(tmp_path):
    # Arrange
    override = tmp_path / "o.yaml"
    override.write_text("threshold_hours: 48\nskip_repos:\n  extra: why\n")
    # Act
    cfg = load_config(override)
    # Assert
    assert (cfg.threshold_hours, {"hermes-agent", "extra"} <= set(cfg.skip_repos)) == (
        48.0,
        True,
    )


def test_explicit_missing_config_is_an_error(tmp_path):
    # Arrange
    missing = tmp_path / "missing.yaml"
    # Act
    call = lambda: load_config(missing)
    # Assert
    with pytest.raises(FileNotFoundError):
        call()


def test_merge_replaces_scalars_and_merges_mappings():
    # Arrange
    base, override = {"a": 1, "m": {"x": 1, "y": 2}}, {"a": 2, "m": {"y": 3}}
    # Act
    merged = merge_config(base, override)
    # Assert
    assert merged == {"a": 2, "m": {"x": 1, "y": 3}}


