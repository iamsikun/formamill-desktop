"""UI3: direct manipulation math — boxes, anchors, Push/Pull and Move with snapping, all committing typed commands."""
from formamill.agent_commands import build_candidate
from formamill.domain import compile_project
from formamill.fixtures import syn_f01
from formamill.ui import viewport as vp


def setup():
    p = syn_f01()
    return p, compile_project(p)


def width(p, iid):
    return p["definitions"][p["instances"][iid]["definition"]]["width"]


def test_cabinet_box_and_anchors():
    p, c = setup()
    (x0, y0, z0), (x1, y1, z1) = vp.cabinet_box(c, "center")
    assert (x0, x1) == (1_000_000, 2_000_000) and z1 == 820_000
    anchors = vp.dimension_anchors(vp.cabinet_box(c, "center"))
    assert anchors["width"][1][0] - anchors["width"][0][0] == 1_000_000
    assert vp.nearest_face(vp.cabinet_box(c, "center"), (1_999_000, 200_000, 400_000)) == (0, 1)


def test_snap():
    assert vp.snap(1_012_000, [1_000_000]) == (1_000_000, True)
    assert vp.snap(1_050_400, [1_000_000]) == (1_050_000, False)


def test_push_pull_right_face_commits_one_width_command():
    p, c = setup()
    box, commands, snapped = vp.push_pull(p, c, "right", 0, 1, 150_000)
    assert box[1][0] == 3_150_000 and not snapped
    updated = build_candidate(p, commands)[0]
    assert width(updated, "right") == 1_150_000
    assert updated["instances"]["right"]["origin"][0] == 2_000_000


def test_push_pull_left_face_moves_and_resizes():
    p, c = setup()
    box, commands, _ = vp.push_pull(p, c, "left", 0, -1, -100_000)
    updated = build_candidate(p, commands)[0]
    assert width(updated, "left") == 1_100_000
    assert updated["instances"]["left"]["origin"][0] == -100_000


def test_push_pull_snaps_to_a_neighbour_face():
    p, c = setup()
    p["instances"]["right"]["origin"][0] = 2_100_000          # a 100 mm gap after the centre cabinet
    c = compile_project(p)
    box, commands, snapped = vp.push_pull(p, c, "center", 0, 1, 90_000)
    assert snapped and box[1][0] == 2_100_000
    assert width(build_candidate(p, commands)[0], "center") == 1_100_000


def test_move_snaps_sides():
    p, c = setup()
    p["instances"]["right"]["origin"][0] = 2_500_000
    c = compile_project(p)
    box, command, snapped = vp.move(p, c, "right", -480_000, 0)
    assert snapped and box[0][0] == 2_000_000
    assert build_candidate(p, [command])[0]["instances"]["right"]["origin"][0] == 2_000_000


def test_rotate_duplicate_and_completeness():
    p, c = setup()
    assert build_candidate(p, [vp.rotate_quarter(p, "left")])[0]["instances"]["left"]["turn"] == 1
    copy = build_candidate(p, [vp.duplicate(p, "right", "right-2")])[0]
    assert copy["instances"]["right-2"]["origin"][0] == 3_000_000
    assert copy["instances"]["right-2"]["definition"] != copy["instances"]["right"]["definition"]
    assert vp.completeness_role(c["parts"][0]) == "warn"
    assert vp.completeness_role(c["parts"][0], in_scope=False) == "line2"
    assert vp.box_rows(((0, 0, 0), (1, 2, 3)))[0]["finished"] == [1, 2, 3]
