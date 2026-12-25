"""A host that cannot be reached is not a host with nothing to commit."""

import pytest

from scitex_dev._core.config import DevConfig, HostConfig, PackageConfig
from scitex_dev._sync._remote import remote_commit


@pytest.fixture
def unreachable(tmp_path):
    """Port 1 of this machine: ssh is refused at once, nothing leaves here."""
    host = HostConfig(name="gone", hostname="127.0.0.1", user="nobody", port=1)
    package = PackageConfig(
        name="demo", local_path=str(tmp_path / "demo"), pypi_name="demo"
    )
    return DevConfig(hosts=[host], packages=[package])


@pytest.mark.parametrize("confirm", [False, True])
def test_an_unreachable_host_is_an_error(unreachable, confirm):
    # Arrange
    # Act
    result = remote_commit("gone", confirm=confirm, config=unreachable)
    # Assert
    assert result["demo"]["status"] == "error"
