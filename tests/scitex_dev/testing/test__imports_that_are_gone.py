"""Tests for `_imports_that_are_gone.py`: dead imports of sister packages and
of the package's own modules.

Each test writes two real packages: `scitex_sister`, put on PYTHONPATH as the
installed one, and a repository `scitex-leaf` that imports it.
"""

from __future__ import annotations

import os
import sys

import pytest

from scitex_dev.testing import imports_that_are_gone


@pytest.fixture
def sister(tmp_path):
    """An installed `scitex_sister` with `living.present`."""
    site = tmp_path / "site"
    package = site / "scitex_sister"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "living.py").write_text("present = 1\n")
    before = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(site)
    yield package
    if before is None:
        del os.environ["PYTHONPATH"]
    else:
        os.environ["PYTHONPATH"] = before


@pytest.fixture
def leaf(tmp_path, sister):
    """Write the source of `scitex_leaf`, return its report."""
    repo = tmp_path / "repo"
    package = repo / "src" / "scitex_leaf"
    package.mkdir(parents=True)

    def report(source, pyproject=""):
        (package / "__init__.py").write_text(source)
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "scitex-leaf"\n' + pyproject
        )
        return imports_that_are_gone(repo)

    return report


EXCEPTION = '[tool.scitex_dev.imports_that_are_gone]\n"{}" = "{}"\n'


def test_a_caught_import_of_a_gone_module_is_found(leaf):
    # Arrange
    source = "try:\n    from scitex_sister.gone import x\nexcept ImportError:\n    x = None\n"
    # Act
    gone = leaf(source).gone
    # Assert
    assert gone == {
        "scitex_sister.gone:x": (
            "src/scitex_leaf/__init__.py:2 (does not exist: scitex_sister.gone)"
        )
    }


def test_a_gone_name_of_a_living_module_is_found(leaf):
    # Arrange
    source = "def later():\n    from scitex_sister.living import absent\n"
    # Act
    gone = leaf(source).gone
    # Assert
    assert list(gone) == ["scitex_sister.living:absent"]


def test_a_gone_name_given_to_try_import_optional_is_found(leaf):
    # Arrange
    source = 'x = try_import_optional("scitex_sister.living", attr="absent")\n'
    # Act
    gone = leaf(source).gone
    # Assert
    assert list(gone) == ["scitex_sister.living:absent"]


def test_living_imports_are_resolved(leaf):
    # Arrange
    source = (
        "import scitex_sister.living\nfrom scitex_sister import living\n"
        "from scitex_sister.living import present\n"
    )
    # Act
    report = leaf(source)
    # Assert
    assert (report.gone, report.resolved) == (
        {},
        [
            "scitex_sister.living",
            "scitex_sister.living:present",
            "scitex_sister:living",
        ],
    )


def test_a_module_made_at_run_time_is_resolved(leaf, sister):
    # Arrange: the umbrella offers its parts this way, there is no file for them
    (sister / "__init__.py").write_text(
        "import sys, types\nsys.modules['scitex_sister.made'] = types.ModuleType('m')\n"
    )
    # Act
    report = leaf("import scitex_sister.made\n")
    # Assert
    assert report.resolved == ["scitex_sister.made"]


def test_a_sister_that_is_not_installed_is_not_checked(leaf):
    # Arrange
    source = "import scitex_nowhere.x\n"
    # Act
    report = leaf(source)
    # Assert
    assert (report.gone, report.resolved, report.not_checked) == (
        {},
        [],
        {"scitex_nowhere.x": "scitex_nowhere is not installed"},
    )


def test_an_empty_folder_left_by_a_removed_sister_is_not_an_installed_one(leaf, sister):
    # Arrange
    (sister.parent / "scitex_removed" / "__pycache__").mkdir(parents=True)
    # Act
    report = leaf("import scitex_removed.x\n")
    # Assert
    assert report.not_checked == {"scitex_removed.x": "scitex_removed is not installed"}


def test_a_sister_module_without_its_own_dependency_is_not_checked(leaf, sister):
    # Arrange
    (sister / "heavy.py").write_text("import no_such_third_party\n")
    # Act
    report = leaf("from scitex_sister.heavy import x\n")
    # Assert
    assert report.not_checked == {
        "scitex_sister.heavy:x": "no_such_third_party is not installed"
    }


def test_a_sister_module_that_refuses_to_load_is_not_checked(leaf, sister):
    # Arrange
    (sister / "strict.py").write_text("raise SystemExit('settings missing')\n")
    # Act
    report = leaf("import scitex_sister.strict\n")
    # Assert
    assert report.not_checked == {
        "scitex_sister.strict": "SystemExit: settings missing"
    }


def test_a_sister_module_broken_by_another_gone_import_is_found(leaf, sister):
    # Arrange
    (sister / "broken.py").write_text("from scitex_sister.gone import y\n")
    # Act
    report = leaf("import scitex_sister.broken\n")
    # Assert
    assert report.gone == {
        "scitex_sister.broken": (
            "src/scitex_leaf/__init__.py:1 (does not exist: scitex_sister.gone)"
        )
    }


def test_the_old_place_of_a_name_is_accepted_beside_the_new_one(leaf):
    # Arrange: two versions of the sister are supported
    source = (
        "try:\n    from scitex_sister.older import present\n"
        "except ImportError:\n    from scitex_sister.living import present\n"
    )
    # Act
    report = leaf(source)
    # Assert
    assert report.gone == {}


def test_a_local_stand_in_does_not_excuse_a_gone_import(leaf, tmp_path):
    # Arrange
    stand_in = tmp_path / "repo" / "src" / "scitex_leaf" / "_noop.py"
    stand_in.write_text("notify = None\n")
    source = (
        "try:\n    from scitex_sister.gone import notify\n"
        "except ImportError:\n    from ._noop import notify\n"
    )
    # Act
    report = leaf(source)
    # Assert
    assert list(report.gone) == ["scitex_sister.gone:notify"]


@pytest.mark.parametrize(
    "line",
    [
        "import scitex_leaf.gone",
        "from . import gone",
        "from .gone import x",
        "from .living import gone",
        "from scitex_leaf.living import gone",
    ],
)
def test_a_gone_own_import_is_found(leaf, tmp_path, line):
    # Arrange
    living = tmp_path / "repo" / "src" / "scitex_leaf" / "living.py"
    living.write_text("present = 1\n")
    # Act
    report = leaf(f"def later():\n    {line}\n")
    # Assert
    assert len(report.gone) == 1


def test_a_living_own_import_is_resolved(leaf, tmp_path):
    # Arrange
    living = tmp_path / "repo" / "src" / "scitex_leaf" / "living.py"
    living.write_text("present = 1\n")
    # Act
    report = leaf("def later():\n    from .living import present\n")
    # Assert
    assert report.resolved == ["scitex_leaf.living:present"]


def test_an_own_module_broken_by_another_gone_import_is_not_the_gone_one(
    leaf, tmp_path
):
    # Arrange: only the line in broken.py is dead
    broken = tmp_path / "repo" / "src" / "scitex_leaf" / "broken.py"
    broken.write_text("from .gone import x\n")
    # Act
    report = leaf("def later():\n    from .broken import x\n")
    # Assert
    assert (list(report.gone), report.not_checked) == (
        ["scitex_leaf.gone:x"],
        {
            "scitex_leaf.broken:x": (
                "it needs scitex_leaf.gone, which does not exist"
            )
        },
    )


def test_an_own_module_that_needs_a_newer_sister_is_not_checked(
    leaf, released, tmp_path
):
    # Arrange: 1.0 is installed, scitex_sister.gone comes with 1.1
    user = tmp_path / "repo" / "src" / "scitex_leaf" / "user.py"
    user.write_text("import scitex_sister.gone\n")
    asked = 'dependencies = ["scitex-sister>=1.1"]\n'
    # Act
    report = leaf("def later():\n    from .user import x\n", asked)
    # Assert
    assert report.not_checked["scitex_leaf.user:x"] == (
        "scitex-sister 1.0 is installed, the package asks for >=1.1"
    )


def test_a_declared_exception_for_an_own_import_is_left_out(leaf):
    # Arrange
    declared = EXCEPTION.format("scitex_leaf._built", "written by the build")
    # Act
    report = leaf("def later():\n    import scitex_leaf._built\n", declared)
    # Assert
    assert (report.gone, report.unneeded_exceptions) == ({}, [])


@pytest.mark.parametrize("line", ["import json.gone", "import no_such_package.x"])
def test_the_standard_library_and_third_parties_are_not_looked_at(leaf, line):
    # Arrange
    source = f"def later():\n    {line}\n"
    # Act
    report = leaf(source)
    # Assert
    assert (report.gone, report.not_checked) == ({}, {})


def test_a_file_that_cannot_be_read_is_not_checked(leaf):
    # Arrange
    source = "import {{ package }}\n"
    # Act
    report = leaf(source)
    # Assert
    assert list(report.not_checked) == ["src/scitex_leaf/__init__.py"]


def test_a_declared_exception_is_left_out(leaf):
    # Arrange
    declared = EXCEPTION.format("scitex_sister.gone", "goes in 2.0")
    # Act
    report = leaf("import scitex_sister.gone\n", declared)
    # Assert
    assert (report.gone, report.unneeded_exceptions) == ({}, [])


def test_an_exception_for_an_import_that_works_is_reported(leaf):
    # Arrange
    declared = EXCEPTION.format("scitex_sister.living", "goes in 2.0")
    # Act
    report = leaf("import scitex_sister.living\n", declared)
    # Assert
    assert report.unneeded_exceptions == ["scitex_sister.living"]


def test_an_exception_for_an_import_no_longer_made_is_reported(leaf):
    # Arrange
    declared = EXCEPTION.format("scitex_sister.gone", "goes in 2.0")
    # Act
    report = leaf("", declared)
    # Assert
    assert report.unneeded_exceptions == ["scitex_sister.gone"]


def test_an_exception_for_a_sister_not_installed_is_kept(leaf):
    # Arrange: nothing can be said about it here
    declared = EXCEPTION.format("scitex_nowhere.x", "goes in 2.0")
    # Act
    report = leaf("import scitex_nowhere.x\n", declared)
    # Assert
    assert report.unneeded_exceptions == []


def test_an_exception_without_a_reason_is_refused(leaf):
    # Arrange
    declared = EXCEPTION.format("scitex_sister.gone", " ")
    # Act
    # Assert
    with pytest.raises(ValueError, match="needs a reason"):
        leaf("import scitex_sister.gone\n", declared)


def test_a_sister_that_ends_the_process_is_named(leaf, sister):
    # Arrange
    (sister / "crash.py").write_text("import os\nos._exit(3)\n")
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="stopped at scitex_sister.crash"):
        leaf("import scitex_sister.crash\n")


@pytest.fixture
def released(sister):
    """`scitex_sister` as an installed distribution, version 1.0."""
    info = sister.parent / "scitex_sister-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: scitex-sister\nVersion: 1.0\n"
    )
    sys.path.append(str(sister.parent))
    yield
    sys.path.remove(str(sister.parent))


def test_a_sister_older_than_asked_for_is_not_checked(leaf, released):
    # Arrange: the source is written for 1.1, which may have the module
    asked = 'dependencies = ["scitex-sister>=1.1"]\n'
    # Act
    report = leaf("import scitex_sister.gone\n", asked)
    # Assert
    assert report.not_checked == {
        "scitex_sister.gone": (
            "scitex-sister 1.0 is installed, the package asks for >=1.1"
        )
    }


@pytest.fixture
def too_old(leaf, released):
    """The report on a living import, where 2.0 is asked for and 1.0 installed."""
    asked = 'dependencies = ["scitex-sister>=2"]\n'
    declared = EXCEPTION.format("scitex_sister.living", "goes in 2.0")
    return leaf("import scitex_sister.living\n", asked + declared)


def test_an_import_that_works_in_an_older_sister_is_not_checked(too_old):
    # Arrange: 2.0 may have removed the module
    why = "scitex-sister 1.0 is installed, the package asks for >=2"
    # Act
    found = too_old.resolved, too_old.not_checked
    # Assert
    assert found == ([], {"scitex_sister.living": why})


def test_an_exception_is_kept_when_an_older_sister_is_installed(too_old):
    # Arrange
    expected = []
    # Act
    unneeded = too_old.unneeded_exceptions
    # Assert
    assert unneeded == expected


def test_a_sister_as_new_as_asked_for_is_checked(leaf, released):
    # Arrange
    asked = 'dependencies = ["scitex-sister>=1.0"]\n'
    # Act
    report = leaf("import scitex_sister.gone\n", asked)
    # Assert
    assert list(report.gone) == ["scitex_sister.gone"]


def test_what_was_not_checked_is_told_by_reason(leaf):
    # Arrange
    report = leaf("import scitex_nowhere.b, scitex_nowhere.a\n")
    # Act
    text = report.not_checked_text()
    # Assert
    assert text == (
        "scitex_nowhere is not installed (scitex_nowhere.a, scitex_nowhere.b)"
    )


def test_a_repository_without_src_is_refused(tmp_path):
    # Arrange
    repo = tmp_path
    # Act
    # Assert
    with pytest.raises(FileNotFoundError, match="no src"):
        imports_that_are_gone(repo)


# EOF
