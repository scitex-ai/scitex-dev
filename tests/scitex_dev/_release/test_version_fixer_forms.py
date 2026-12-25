"""Every usual way to write ``__version__`` is replaced, never doubled."""

import pytest

from scitex_dev._release.version_fixer import fix_version


def _repo(tmp_path, body):
    init = tmp_path / "src" / "demo" / "__init__.py"
    init.parent.mkdir(parents=True)
    init.write_text(body)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n')
    return init


@pytest.mark.parametrize(
    "line",
    [
        "__version__ = '0.1.0'",
        '__version__ = "0.1.0"  # keep in step',
        '__version__: str = "0.1.0"',
    ],
)
def test_the_old_value_is_gone(tmp_path, line):
    # Arrange
    init = _repo(tmp_path, f"{line}\n\nFOO = 1\n")
    # Act
    fix_version(tmp_path)
    # Assert
    assert "0.1.0" not in init.read_text()


@pytest.mark.parametrize(
    "body",
    [
        "from ._version import __version__\n",
        "__version__ = read_it()\n",
        '__version__ = "0.1" + ".0"\n',
    ],
)
def test_an_unknown_form_is_left_alone(tmp_path, body):
    # Arrange
    init = _repo(tmp_path, body)
    # Act
    result = fix_version(tmp_path)
    # Assert
    assert (result.action, init.read_text()) == ("left_alone", body)
