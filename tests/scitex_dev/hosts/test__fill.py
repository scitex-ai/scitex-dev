"""Completing a private hosts.yaml adds what is missing and changes nothing."""

import contextlib

import pytest
import yaml

from scitex_dev.hosts import HostRegistryError, list_hosts, resolve
from scitex_dev.hosts._fill import fill_hosts_yaml, packaged_hosts

PACKAGED = {
    "lab-01": {
        "kind": "compute",
        "ssh_alias": "lab-01",
        "scitex_root": "~/.scitex",
        "requested_address": "192.0.2.11",
    },
    "disk-01": {
        "kind": "storage",
        "ssh_alias": "disk-01",
        "scitex_root": "~/.scitex",
        "aliases": ["disk", "old-disk"],
    },
}
OLD_FILE = """\
# written by hand
version: 3
hosts:
  # the big one
  lab-01:
    kind: compute   # keep me
    ssh_alias: null
    scitex_root: "/data/own"
  extra:
    kind: storage
    ssh_alias: extra
    scitex_root: "~/.scitex"
    aliases: [disk]
"""


@pytest.fixture
def old_file(tmp_path):
    path = tmp_path / "hosts.yaml"
    path.write_text(OLD_FILE)
    path.chmod(0o664)
    return path


def mode(path):
    return path.stat().st_mode & 0o777


def test_look_names_what_is_held_and_missing(old_file):
    # Arrange
    # Act
    report = fill_hosts_yaml(old_file, packaged=PACKAGED).to_dict()
    # Assert
    assert report == {
        "path": str(old_file),
        "existed": True,
        "mode": "664",
        "held": ("lab-01", "extra"),
        "missing_hosts": ("disk-01",),
        "missing_fields": ("lab-01.requested_address",),
        "kept_different": ("lab-01.ssh_alias", "lab-01.scitex_root"),
        "written": False,
        "complete": False,
    }


def test_look_changes_neither_content_nor_mode(old_file):
    # Arrange
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED)
    # Assert
    assert (old_file.read_text(), mode(old_file)) == (OLD_FILE, 0o664)


def test_write_keeps_every_existing_line_in_order(old_file):
    # Arrange
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    remaining = iter(old_file.read_text().splitlines())
    # Act
    kept = all(line in remaining for line in OLD_FILE.splitlines())
    # Assert
    assert kept


def test_write_adds_the_missing_address(old_file):
    # Arrange
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    # Assert
    assert resolve("lab-01", hosts_path=old_file).requested_address == "192.0.2.11"


def test_a_name_in_use_keeps_its_machine(old_file):
    # Arrange
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    names = [resolve(n, hosts_path=old_file).name for n in ("disk", "old-disk")]
    # Assert
    assert names == ["extra", "disk-01"]


def test_write_makes_the_file_private(old_file):
    # Arrange
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    # Assert
    assert mode(old_file) == 0o600


def test_a_second_write_changes_nothing(old_file):
    # Arrange
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    first = old_file.read_text()
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    # Assert
    assert old_file.read_text() == first


def test_a_complete_file_open_to_others_is_not_complete(old_file):
    # Arrange
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    old_file.chmod(0o777)
    # Act
    report = fill_hosts_yaml(old_file, packaged=PACKAGED)
    # Assert
    assert (report.missing_fields, report.complete) == ((), False)


def test_a_complete_file_open_to_others_becomes_private(old_file):
    # Arrange
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    old_file.chmod(0o777)
    # Act
    fill_hosts_yaml(old_file, packaged=PACKAGED, write=True)
    # Assert
    assert mode(old_file) == 0o600


def test_a_linked_file_is_completed_where_it_lies(old_file, tmp_path):
    # Arrange
    link = tmp_path / "link.yaml"
    link.symlink_to(old_file)
    # Act
    fill_hosts_yaml(link, packaged=PACKAGED, write=True)
    # Assert
    assert link.is_symlink() and "disk-01" in old_file.read_text()


UNSAFE = pytest.mark.parametrize(
    "text",
    [
        "hosts: {lab-01: {kind: compute}}\n",
        "hosts:\n  lab-01: {kind: compute}\n",
        "hosts:\n  lab-01:\n",
        "hosts:\n",
        "",
        "hosts: [\n",
    ],
)


@UNSAFE
def test_a_file_it_cannot_extend_safely_is_refused(tmp_path, text):
    # Arrange
    path = tmp_path / "hosts.yaml"
    path.write_text(text)
    # Act
    # Assert
    with pytest.raises(HostRegistryError, match="Nothing was changed"):
        fill_hosts_yaml(path, packaged=PACKAGED, write=True)


@UNSAFE
def test_a_refused_file_is_left_untouched(tmp_path, text):
    # Arrange
    path = tmp_path / "hosts.yaml"
    path.write_text(text)
    # Act
    with contextlib.suppress(HostRegistryError):
        fill_hosts_yaml(path, packaged=PACKAGED, write=True)
    # Assert
    assert path.read_text() == text


def test_a_missing_file_is_written_whole(tmp_path):
    # Arrange
    path = tmp_path / "new" / "hosts.yaml"
    # Act
    fill_hosts_yaml(path, write=True)
    # Assert
    assert yaml.safe_load(path.read_text())["hosts"] == packaged_hosts()


def test_looking_for_a_missing_file_does_not_create_it(tmp_path):
    # Arrange
    path = tmp_path / "hosts.yaml"
    # Act
    report = fill_hosts_yaml(path)
    # Assert
    assert (path.exists(), report.held, report.complete) == (False, (), False)


def test_first_use_writes_a_private_file(tmp_path):
    # Arrange
    path = tmp_path / "hosts.yaml"
    # Act
    list_hosts(hosts_path=path)
    # Assert
    assert mode(path) == 0o600
