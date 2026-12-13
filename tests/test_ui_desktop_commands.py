"""Shop-setting edits from the window go through the kernel, and never through models or external clients."""
import pytest

from formamill.agent_commands import COMMAND_SCHEMA, DESKTOP_ONLY, build_candidate
from formamill.agent_service import TOOLS
from formamill.domain import DesignError
from formamill.fixtures import syn_box

STOCK = {"action": "SetStockProfile", "width": 2800, "height": 2070, "trim": 5, "kerf": 4.4, "unit": "mm"}
RATES = {"action": "SetQuoteRates", "rates": {"material": {"REF_WHITE_18": "850.00"}}}


def test_desktop_commands_apply_through_the_kernel():
    p, _, change = build_candidate(syn_box(), [STOCK], desktop=True)
    assert p["stock_profile"]["width"] == 2_800_000 and p["stock_profile"]["kerf"] == 4_400
    assert change["fields"]
    p, _, _ = build_candidate(syn_box(), [RATES], desktop=True)
    assert p["quote_rates"] == {"material": {"REF_WHITE_18": "850.00"}}


@pytest.mark.parametrize("command", [STOCK, RATES])
def test_desktop_commands_are_not_in_the_public_schema(command):
    with pytest.raises(DesignError):
        build_candidate(syn_box(), [command])
    actions = {entry["properties"]["action"]["enum"][0] for entry in COMMAND_SCHEMA["anyOf"]}
    assert not actions & DESKTOP_ONLY
    assert str(TOOLS["preview"][1]).count("SetStockProfile") == 0


def test_stock_and_rates_are_validated():
    # Stock too small for the boards is allowed: the parts become named unplaced issues in the layout (G4).
    small, _, _ = build_candidate(syn_box(), [{**STOCK, "width": 100, "height": 100}], desktop=True)
    assert small["stock_profile"]["width"] == 100_000
    with pytest.raises(DesignError):
        build_candidate(syn_box(), [{**STOCK, "kerf": 0.0001}], desktop=True)
    with pytest.raises(Exception):
        build_candidate(syn_box(), [{"action": "SetQuoteRates", "rates": {"material": {"REF_WHITE_18": "lots"}}}],
                        desktop=True)
