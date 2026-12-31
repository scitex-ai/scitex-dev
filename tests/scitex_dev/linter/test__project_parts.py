"""What lies above the project does not decide which rules run."""

from pathlib import Path

import pytest

from scitex_dev.linter._collect import collect_files
from scitex_dev.linter._project_parts import project_parts
from scitex_dev.linter._research_scope import is_test_file
from scitex_dev.linter._source_helpers import is_script


def _project(tmp_path, above, marker):
    root = tmp_path / above / "demo"
    root.mkdir(parents=True)
    (root / marker).write_text("")
    path = root / "tools" / "run.py"
    path.parent.mkdir()
    path.write_text("x = 1\n")
    return path


@pytest.mark.parametrize("marker", [".git", "pyproject.toml"])
def test_the_parts_begin_at_the_project(tmp_path, marker):
    # Arrange
    path = _project(tmp_path, "src", marker)
    # Act
    parts = project_parts(path)
    # Assert
    assert parts == ("tools", "run.py")


def test_without_a_project_every_part_counts():
    # Arrange
    path = Path("/no-such-folder/src/run.py")
    # Act
    parts = project_parts(path)
    # Assert
    assert parts == path.parts


def test_a_project_below_src_still_has_scripts(tmp_path):
    # Arrange
    path = _project(tmp_path, "src", ".git")
    # Act
    script = is_script(str(path))
    # Assert
    assert script is True


def test_a_project_below_test_is_not_all_tests(tmp_path):
    # Arrange
    path = _project(tmp_path, "test", ".git")
    # Act
    is_test = is_test_file(str(path))
    # Assert
    assert is_test is False


def test_a_project_below_venv_has_files(tmp_path):
    # Arrange
    path = _project(tmp_path, "venv", ".git")
    # Act
    files = collect_files(path.parents[1])
    # Assert
    assert files == [path]


def test_an_environment_inside_the_project_is_skipped(tmp_path):
    # Arrange
    path = _project(tmp_path, "work", ".git")
    package = path.parents[1] / ".venv" / "lib.py"
    package.parent.mkdir()
    package.write_text("x = 1\n")
    # Act
    files = collect_files(path.parents[1])
    # Assert
    assert files == [path]
