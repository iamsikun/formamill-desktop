"""UI7: the Start list reads projects without the engine and searches names and cabinet IDs."""
import json
import time
import zipfile
from xml.sax.saxutils import quoteattr

from formamill.domain import digest, encode
from formamill.fixtures import syn_box, syn_f01
from formamill.storage import save
from formamill.ui import projects


def fcstd(path, p):
    xml = ('<?xml version="1.0"?><Document><Objects><Object name="FormaMillFurniture"><Properties>'
           f'<Property name="ProjectJSON" type="App::PropertyString"><String value={quoteattr(encode(p))}/></Property>'
           '</Properties></Object></Objects></Document>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Document.xml", xml)


def test_reads_fmill_and_fcstd_and_ranks_newest_first(tmp_path):
    a = tmp_path / "Kitchen 厨房.fmill"
    save(a, syn_f01(), expected_revision=None)
    b = tmp_path / "Box.FCStd"
    fcstd(b, syn_box())
    broken = tmp_path / "Broken.fmill"
    broken.write_text("not a database")
    rows = projects.rows([a, b, broken], "en", stages={str(b): "make"})
    by_name = {r["name"]: r for r in rows}
    assert by_name["Kitchen 厨房"]["revision"] == digest(syn_f01())[:6]
    assert by_name["Kitchen 厨房"]["cabinets"] == ["center", "left", "right"]
    assert by_name["Box"]["stage"] == "Make" and by_name["Box"]["status"].endswith("issues")
    assert by_name["Broken"]["status"] == "Cannot be read"
    assert rows[0]["mtime"] >= rows[-1]["mtime"]


def test_search_projects_and_cabinet_ids(tmp_path):
    a = tmp_path / "Kitchen.fmill"
    save(a, syn_f01(), expected_revision=None)
    b = tmp_path / "Box.fmill"
    save(b, syn_box(), expected_revision=None)
    rows = projects.rows([a, b])
    assert [r["name"] for r in projects.search(rows, "center")] == ["Kitchen"]
    assert [r["name"] for r in projects.search(rows, "box")] == ["Box"]
    assert len(projects.search(rows, "")) == 2


def test_edited_label():
    now = time.time()
    assert projects.edited_label(now, "en", now).startswith("Today ")
    assert projects.edited_label(now - 86400 * 40, "en", now)[:2] == "20"
