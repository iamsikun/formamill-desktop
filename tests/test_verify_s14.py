from copy import deepcopy

import pytest

from tools.verify_s14 import verify_windows_isolation


@pytest.fixture
def disconnected_report():
    snapshot = {"os": {"ProductType": 1, "BuildNumber": "26300"},
                "processors": [{"Architecture": 9}], "active_adapters": [], "default_routes": []}
    return {"mode": "offline-workflow", "windows_offline_verified": True,
            "windows_network_isolation": "adapters-disconnected", "windows_before": snapshot,
            "windows_after": deepcopy(snapshot)}


def test_disconnected_verification_needs_no_firewall_receipt(tmp_path, disconnected_report):
    assert verify_windows_isolation(tmp_path, {}, disconnected_report) == "adapters-disconnected"


@pytest.mark.parametrize("snapshot, field, value", [
    ("windows_before", "active_adapters", [{"Name": "Ethernet"}]),
    ("windows_after", "default_routes", [{"DestinationPrefix": "::/0"}]),
    ("windows_after", "processors", []),
])
def test_disconnected_verification_requires_both_network_snapshots(tmp_path, disconnected_report, snapshot, field, value):
    disconnected_report[snapshot][field] = value
    with pytest.raises(AssertionError):
        verify_windows_isolation(tmp_path, {}, disconnected_report)
