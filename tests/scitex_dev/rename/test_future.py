"""The tree in memory: what meets, and where things end up."""

import pytest

from scitex_dev.rename.future import FutureTree, same_content


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x").write_text("1")
    (tmp_path / "b").mkdir()
    return FutureTree(tmp_path)


def test_remembered_file_is_found_after_its_directory_moved(tree):
    # Arrange
    first = tree.root / "a" / "x"
    tree.remember(first)
    # Act
    tree.move_directory(tree.current(tree.root / "a"), tree.root / "c" / "d")
    # Assert
    assert tree.final_path(first) == tree.root / "c" / "d" / "x"


def test_directory_cannot_move_into_itself(tree):
    # Arrange
    node = tree.current(tree.root / "a")
    # Act
    tree.move_directory(node, tree.root / "a" / "deeper")
    # Assert
    assert len(tree.conflicts) == 1


def test_a_freed_name_can_be_taken(tree):
    # Arrange
    tree.move_directory(tree.current(tree.root / "b"), tree.root / "c")
    # Act
    tree.move_directory(tree.current(tree.root / "a"), tree.root / "b")
    # Assert
    assert tree.conflicts == []


@pytest.mark.parametrize("other,expected", [("same", True), ("else", False)])
def test_same_content_compares_the_bytes(tmp_path, other, expected):
    # Arrange
    (tmp_path / "one").write_text("same")
    (tmp_path / "two").write_text(other)
    # Act
    result = same_content(tmp_path / "one", tmp_path / "two")
    # Assert
    assert result is expected


def test_link_is_not_the_same_as_its_file(tmp_path):
    # Arrange
    (tmp_path / "one").write_text("same")
    (tmp_path / "two").symlink_to("one")
    # Act
    result = same_content(tmp_path / "one", tmp_path / "two")
    # Assert
    assert result is False
