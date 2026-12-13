"""Library templates produce valid typed Insert commands through the command kernel."""
from formamill.agent_commands import build_candidate
from formamill.fixtures import syn_f01
from formamill.ui.library import TEMPLATES, insert_command, next_id


def test_every_template_inserts_through_the_kernel():
    for family in TEMPLATES:
        p = syn_f01()
        iid = next_id(p, family)
        updated, compiled, change = build_candidate(p, [insert_command(p, family, iid)])
        assert iid in updated["instances"]
        assert change["instances"] == [iid]


def test_placement_goes_to_the_end_of_the_floor_row():
    p = syn_f01()
    cmd = insert_command(p, "base", "B-01")
    assert cmd["position"] == [3000.0, 0, 0] and cmd["unit"] == "mm"
    assert insert_command(p, "wall", "W-01")["position"][2] == 1450
    assert next_id(p, "base") == "B-01"
