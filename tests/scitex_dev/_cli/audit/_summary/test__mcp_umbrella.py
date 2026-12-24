"""Tests for scitex_dev._cli.audit._summary._mcp_umbrella — real files, no import."""

from __future__ import annotations

import pytest

from scitex_dev._cli.audit._summary._mcp_umbrella import (
    UmbrellaNotReadable,
    read_umbrella,
)

LOOP = (
    '_MCP_PATH_CANDIDATES: tuple[str, ...] = ("_mcp_server", "_mcp.server")\n'
    '_MCP_ATTR_CANDIDATES = ("mcp", "server", "app")\n'
)


@pytest.fixture
def umbrella(tmp_path):
    """Write the files of `scitex/_mcp/` and read them."""

    def write(**files: str):
        folder = tmp_path / "_mcp"
        folder.mkdir()
        for name, source in {"__init__": LOOP, **files}.items():
            (folder / f"{name}.py").write_text(source)
        return read_umbrella(tmp_path)

    return write


def test_the_places_where_the_umbrella_looks_are_read(umbrella):
    # Arrange
    expected = ("_mcp_server", "_mcp.server")
    # Act
    found = umbrella().paths
    # Assert
    assert found == expected


def test_the_names_of_the_server_are_read(umbrella):
    # Arrange
    expected = ("mcp", "server", "app")
    # Act
    found = umbrella().attributes
    # Assert
    assert found == expected


def test_a_direct_mount_is_found_with_its_line(umbrella):
    # Arrange
    source = "def register(mcp, sub):\n    mcp.mount(sub)\n"
    # Act
    found = umbrella(_extra=source).direct_mounts()
    # Assert
    assert found == ["_extra.py:2"]


def test_the_shim_itself_may_mount(umbrella):
    # Arrange
    source = "def safe_mount(mcp, sub):\n    mcp.mount(sub)\n"
    # Act
    found = umbrella(_compat=source).direct_mounts()
    # Assert
    assert found == []


def test_a_tool_written_around_a_package_is_found(umbrella):
    # Arrange
    source = (
        "@mcp.tool()\n"
        "async def notify(text):\n"
        "    from scitex_notification._mcp import send\n"
    )
    # Act
    found = umbrella(_extra=source).hand_wrapped("scitex_notification")
    # Assert
    assert found == ["notify"]


def test_a_package_whose_name_begins_the_same_is_not_blamed(umbrella):
    # Arrange
    source = "@mcp.tool\ndef show():\n    import scitex_iolike\n"
    # Act
    found = umbrella(_extra=source).hand_wrapped("scitex_io")
    # Assert
    assert found == []


def test_the_result_helpers_do_not_make_a_tool_one_of_scitex_dev(umbrella):
    # Arrange
    source = "@mcp.tool()\ndef show():\n    from scitex_dev import mcp_utils\n"
    # Act
    found = umbrella(_extra=source).hand_wrapped("scitex_dev")
    # Assert
    assert found == []


def test_a_package_without_the_folder_is_not_readable(tmp_path):
    # Arrange
    empty = tmp_path
    # Act
    # Assert
    with pytest.raises(UmbrellaNotReadable, match="has no `_mcp/__init__.py`"):
        read_umbrella(empty)


def test_a_loop_that_no_longer_says_where_it_looks_is_not_readable(umbrella):
    # Arrange
    loop = "def register_all_tools(mcp):\n    pass\n"
    # Act
    # Assert
    with pytest.raises(UmbrellaNotReadable, match="no longer says"):
        umbrella(__init__=loop)


def test_a_file_with_a_syntax_error_is_not_readable(umbrella):
    # Arrange
    source = "def register(:\n"
    # Act
    # Assert
    with pytest.raises(UmbrellaNotReadable, match="_extra.py` cannot be read"):
        umbrella(_extra=source)


# EOF
