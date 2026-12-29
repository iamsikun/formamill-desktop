"""The tour a customer walks through: its words, places, stored light, file, live link and replies. All inputs are made up."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

import numpy as np
import pytest

from formamill import staging
from formamill.agent_commands import build_candidate
from formamill.domain import DesignError, compile_project
from formamill.fixtures import syn_f03
from formamill.render import photograph
from formamill.render.tour import live, story
from test_photo_files import sketch  # noqa: F401 (a fixture)

CAMERAS = [{"action": "SetCamera", "id": name, "look_at": "vanity", "height": 1550, "unit": "mm", "lens_mm": 28} for name in ("door", "sink")]


def apply(project, *commands):
    return build_candidate(project, list(commands))[0]


# ------------------------------------------------------------------------------------------ words
def test_commands_write_a_tour_without_touching_the_boards():
    p = syn_f03()
    before = compile_project(p)["manufacturing_digest"]
    made = apply(p, *CAMERAS, {"action": "SetPlace", "camera": "door", "name": " From the door ", "caption": "Two doors."},
                 {"action": "SetPlace", "camera": "sink", "stop": 1}, {"action": "SetTour", "title": "Bathroom", "finishes": ["fronts"]})
    tour = made["staging"]["tour"]
    assert [r["camera"] for r in tour["places"]] == ["sink", "door"] and tour["places"][1]["name"] == "From the door"
    assert compile_project(made)["manufacturing_digest"] == before
    tour = apply(made, {"action": "SetTour", "order": ["door", "sink"]})["staging"]["tour"]
    assert [r["camera"] for r in tour["places"]] == ["door", "sink"]
    fewer = apply(made, {"action": "RemoveStaging", "id": "door", "kind": "camera"})
    assert [r["camera"] for r in fewer["staging"]["tour"]["places"]] == ["sink"] and "door" not in fewer["staging"]["cameras"]
    assert "tour" not in apply(made, {"action": "SetTour", "remove": True})["staging"]
    for command in ({"action": "SetPlace", "camera": "nowhere"}, {"action": "RemoveStaging", "id": "nowhere", "kind": "place"},
                    {"action": "SetTour", "order": ["door", "door"]}):
        with pytest.raises(DesignError):
            apply(made, command)
    with pytest.raises(staging.StagingError, match="once"):
        staging.check_tour({"places": [{"camera": "door"}, {"camera": "door"}]}, {"door": {}})


def test_a_number_in_a_caption_needs_the_design_behind_it():
    lengths, counts = story.facts(compile_project(syn_f03()))
    width = max(lengths)
    rows = [{"caption": f"It is {width:g} mm wide."}, {"caption": f"It is {width / 10:g} cm wide and 9.87 m high."}, {"name": "Room 7", "caption": "Seats 41."}]
    assert story.unsupported(rows, lengths, counts) == [(2, "9.87 m"), (3, "41")]


def test_place_names_are_never_the_file_s_scene_numbers():
    assert [story.label(*a) for a in (("", "Scene 12", 2, "en"), ("", "Bar", 1, "en"), (" Door ", "Scene 1", 1, "en"), (None, None, 3, "zh"))] == [
        "View 2", "Bar", "Door", "视角 3"]
    with pytest.raises(DesignError, match="Place 1"):
        story.story({"places": [{"camera": "a", "scene": 2}]})
    with pytest.raises(DesignError):
        story.story({"places": [{"eye": [0, 0, 1]}]})


# ------------------------------------------------------------------------------------------ the file
def test_without_a_graphics_chip_the_tour_is_a_page_of_photos(sketch, tmp_path):  # noqa: F811
    spec = photograph.job({"mode": "tour", "quality": "draft", "language": "en", "title": "<b>House", "folder": True,
                           "places": [{"scene": 0, "name": "Front", "caption": "A & B"}]})
    made = photograph.run(sketch, tmp_path / "out", spec, tmp_path / "cache", device="cpu")
    text = (tmp_path / "out/tour.html").read_text(encoding="utf-8")
    assert not made["contents"]["walk"] and made["contents"]["places"][0]["name"] == "Front"
    assert "&lt;b&gt;House" in text and "<b>House" not in text and "A &amp; B" in text and "Red gloss" not in text and "Painted" not in text
    folder = {p.relative_to(tmp_path / "out/tour").as_posix() for p in (tmp_path / "out/tour").rglob("*") if p.is_file()}
    assert {"index.html", "photos/0-day.webp"} <= folder
    assert {"tour.html", "cover.jpg", "tour/index.html"} <= {f["name"] for f in made["files"]}


def test_the_walk_holds_every_part_it_needs_and_no_names(sketch, tmp_path):  # noqa: F811
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"mode": "tour", "quality": "draft", "language": "en", "auto": True, "repaint": ["Red gloss"], "folder": True}))
    run = lambda out: subprocess.run([sys.executable, "-m", "formamill.render.photograph", sketch, out, "--cache", tmp_path / "cache", "--job", job],  # noqa: E731
                                     capture_output=True, text=True, timeout=600)
    done = run(tmp_path / "a")
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    found = json.loads((tmp_path / "a/photo-manifest.json").read_text())["contents"]
    if not found["walk"]:
        pytest.skip("this computer has no graphics chip for the walk")
    text = (tmp_path / "a/tour.html").read_text(encoding="utf-8")
    head = json.loads(re.search(r'id="head"[^>]*>(.*?)</script>', text, re.S)[1])
    assert head["surfaces"][0]["label"] == "Finish 1" and head["places"] and not head["live"]
    assert "Red gloss" not in text and "Painted" not in text and "http://" not in re.sub(r"http://www\.w3\.org/\S+", "", text) and "https://" not in text
    assert (tmp_path / "a/tour/space.bin").stat().st_size and text.count("<script") == 4
    again = run(tmp_path / "b")                         # the space is kept
    assert again.returncode == 0 and "progress light" not in again.stdout and "progress photo" in again.stdout


def test_a_wall_of_light_fits_the_page_and_keeps_its_shape():
    pytest.importorskip("mitsuba")
    from formamill.render.device import choose
    choose("cpu")
    from formamill.render.tour import charts, space
    pos = np.array([[0, 0, 0], [4, 0, 0], [4, 0, 2.5], [0, 0, 2.5], [0, 0, 0], [0, 3, 0], [4, 3, 0], [4, 0, 0]], np.float32)
    tri = np.array([[0, 2, 1], [0, 3, 2], [4, 6, 5], [4, 7, 6]])
    made = space.Space(pos=pos, normal=np.repeat([[0, 1, 0], [0, 0, 1]], 4, axis=0).astype(np.float32), uv=np.zeros((8, 2), np.float32), tri=tri,
                       front=np.zeros(4, int), back=np.full(4, -1), part=np.zeros(4, int), paints=[space.Paint()],
                       box=((0, 0), (4, 3)), base=0., ceiling=2.5, source=None)
    laid = charts.lay(made, np.arange(4), np.tile([1, 0], (4, 1)))
    assert laid.piece.max() == 1 and laid.mapped.all() and not len(laid.small)
    size = np.ptp(laid.spot.reshape(-1, 3, 2), axis=1).max(axis=1)
    assert np.allclose(size * laid.texel, 4, atol=.05)
    assert len(np.unique(laid.used)) == len(laid.used) and laid.points[:, 0].min() > 0 and laid.points[:, 0].max() < 4


# ------------------------------------------------------------------------------------------ the live link
@pytest.fixture
def shown(tmp_path):
    (tmp_path / "photos").mkdir()
    (tmp_path / "index.html").write_bytes(b'<script>{"live":false}</script>')
    (tmp_path / "photos/0-day.webp").write_bytes(b"picture")
    (tmp_path / "private.txt").write_text("no")
    heard = []
    server = live.Live(tmp_path, lambda *a: heard.append(a), host="127.0.0.1")
    yield server, heard
    server.close()


def ask(server, method, path, body=None, **headers):
    where = urlsplit(server.url)
    with closing(http.client.HTTPConnection(where.hostname, where.port, timeout=5)) as c:
        c.request(method, path, body, {"Content-Type": "application/json", "Origin": f"http://{where.netloc}", **headers} if method == "POST" else headers)
        reply = c.getresponse()
        return reply.status, reply.read()


def test_only_the_tour_is_served_and_only_at_the_secret_address(shown):
    server, _ = shown
    base = urlsplit(server.url).path
    assert ask(server, "GET", base) == (200, b'<script>{"live":true}</script>')
    assert ask(server, "GET", base + "photos/0-day.webp") == (200, b"picture")
    for path in ("/", "/index.html", "/" + "a" * 32 + "/", base + "private.txt", base + "../private.txt", base + "%2e%2e/private.txt", base + "photos"):
        assert ask(server, "GET", path)[0] == 404, path
    assert ask(server, "GET", base, Host="evil.example")[0] == 404


def test_what_a_customer_sends_is_limited_and_only_handed_over(shown):
    server, heard = shown
    base = urlsplit(server.url).path
    assert ask(server, "POST", base + "say", b'{"text":"warmer please"}')[0] == 204
    assert ask(server, "POST", base + "send", b'{"format":"formamill-choices"}')[0] == 204
    assert heard == [("say", "warmer please"), ("send", b'{"format":"formamill-choices"}')]
    for path, body, headers, status in (("say", b'{"text":1}', {}, 400), ("say", b"[]", {}, 400), ("say", b"x" * 3000, {}, 413),
                                        ("say", b'{"text":"x"}', {"Origin": "http://evil.example"}, 404), ("other", b"{}", {}, 404),
                                        ("say", b'{"text":"x"}', {"Content-Type": "text/plain"}, 400)):
        assert ask(server, "POST", base + path, body, **headers)[0] == status
    assert len(heard) == 2
    server._left = 1
    assert [ask(server, "POST", base + "say", b'{"text":"x"}')[0] for _ in range(3)] == [204, 429, 429]


def test_the_app_starts_without_loading_the_tour_maker():
    code = ("import sys, formamill.render.offer, formamill.staging, formamill.agent_commands; "
            "print([m for m in sys.modules if m.startswith('formamill.render.tour') or m == 'mitsuba'])")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parents[1]).stdout.strip() == "[]"


def test_every_module_can_be_read_by_the_python_inside_the_packaged_app():
    """FreeCAD brings Python 3.11, where a quote may not be used again inside its own f-string."""
    if sys.version_info < (3, 12):
        return                                          # 3.11 refuses such a file by itself
    import tokenize
    for path in (Path(__file__).parents[1] / "formamill").rglob("*.py"):
        around = []
        with path.open("rb") as file:
            for token in tokenize.tokenize(file.readline):
                kind = tokenize.tok_name[token.type]
                if kind in ("FSTRING_START", "STRING"):
                    quote = token.string.lstrip("rRbBfFuU")
                    quote = quote[:3] if quote[:3] in ('"""', "'''") else quote[0]
                    assert quote not in around, f"{path.name}:{token.start[0]}"
                    if kind == "FSTRING_START":
                        around.append(quote)
                elif kind == "FSTRING_END":
                    around.pop()


def test_what_the_windows_use_finds_its_libraries_inside_the_app():
    """The packaged app starts without NumPy and the others. They are beside it, and must be fetched before use."""
    import numpy
    root, site = Path(__file__).parents[1], Path(numpy.__file__).parents[1]
    for name in ("render.offer", "render.match", "render.photograph", "render.surfaces", "qr", "render.tour.live"):
        code = f"import sys, formamill.{name}; assert not {{'mitsuba', 'drjit'}} & set(sys.modules), 'the renderer belongs in the worker'"
        run = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, cwd=root,
                             env={**os.environ, "FORMAMILL_SITE": str(site), "PYTHONPATH": str(root)})
        assert run.returncode == 0, (name, run.stderr[-600:])
