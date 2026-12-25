"""A mistake in the settings is named; it neither stops the linter nor hides."""

import pytest

from scitex_dev.linter.config import load_config

_TABLE = "[tool.scitex-dev.linter]\n"


def _project(tmp_path, text):
    (tmp_path / "pyproject.toml").write_text(_TABLE + 'library_dirs = ["parent"]\n')
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text(text)
    return project


def test_an_unknown_key_is_named(tmp_path):
    # Arrange
    project = _project(tmp_path, _TABLE + 'dependencies = ["x"]\n')
    # Act
    # Assert
    with pytest.warns(UserWarning, match="no setting 'dependencies'"):
        load_config(str(project))


@pytest.mark.filterwarnings("ignore:.*no setting")
def test_the_other_keys_still_count(tmp_path):
    # Arrange
    text = _TABLE + 'dependencies = ["x"]\nlibrary_dirs = ["mine"]\n'
    project = _project(tmp_path, text)
    # Act
    config = load_config(str(project))
    # Assert
    assert config.library_dirs == ["mine"]


def test_a_broken_file_is_named(tmp_path):
    # Arrange
    project = _project(tmp_path, "[tool\n")
    # Act
    # Assert
    with pytest.warns(UserWarning, match="cannot be read"):
        load_config(str(project))


@pytest.mark.filterwarnings("ignore:.*cannot be read")
def test_a_broken_file_does_not_borrow_the_parents_settings(tmp_path):
    # Arrange
    project = _project(tmp_path, "[tool\n")
    # Act
    config = load_config(str(project))
    # Assert
    assert config.library_dirs != ["parent"]
