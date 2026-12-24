"""Notices: said on stderr, and kept once for the hook command."""

from scitex_dev.hooks._notices import notify, take_notices


def test_notices_are_handed_over_in_order():
    # Arrange
    take_notices()
    notify("first line")
    notify("second line")
    # Act
    lines = take_notices()
    # Assert
    assert lines == ["first line", "second line"]


def test_notices_are_handed_over_only_once():
    # Arrange
    notify("a line")
    take_notices()
    # Act
    lines = take_notices()
    # Assert
    assert lines == []
