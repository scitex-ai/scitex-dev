"""The machine list may leave the package only after every machine has its own."""

from pathlib import Path

import pytest
import yaml

from scitex_dev.hosts._fill import packaged_hosts

DELIVERY = yaml.safe_load(
    Path(__file__).with_name("private_hosts_delivery.yaml").read_text()
)
_EXAMPLE_NETWORK = "192.0.2."


def release_allowed(hosts: dict, delivery: dict) -> bool:
    """Whether these packaged hosts may be released in this delivery state."""
    addresses = [
        record["requested_address"]
        for record in hosts.values()
        if "requested_address" in record
        and not record["requested_address"].startswith(_EXAMPLE_NETWORK)
    ]
    whole = (
        len(hosts) >= delivery["packaged_machines"]
        and len(addresses) >= delivery["packaged_addresses"]
    )
    return whole or delivery["confirmed"] is True


def test_this_version_may_be_released():
    # Arrange
    hosts = packaged_hosts()
    # Act
    allowed = release_allowed(hosts, DELIVERY)
    # Assert
    assert allowed, (
        "The machine list left the package, but private_hosts_delivery.yaml "
        "does not confirm that every machine holds it in its own hosts.yaml."
    )


@pytest.mark.parametrize(
    "hosts",
    [
        pytest.param({}, id="no-list"),
        pytest.param(
            {f"m{n}": {"requested_address": f"192.0.2.{n}"} for n in range(10)},
            id="invented-examples",
        ),
        pytest.param({f"m{n}": {} for n in range(10)}, id="names-without-addresses"),
    ],
)
def test_a_dropped_list_is_refused_until_delivery_is_confirmed(hosts):
    # Arrange
    states = ({**DELIVERY, "confirmed": False}, {**DELIVERY, "confirmed": True})
    # Act
    verdicts = [release_allowed(hosts, state) for state in states]
    # Assert
    assert verdicts == [False, True]
