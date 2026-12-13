"""Only complete axis-aligned local boxes with orthogonal placed axes are panel candidates."""
from itertools import combinations, product

import pytest
from openskp.model import Definition, Edge, Face, Instance, SkpModel, Vertex

from formamill.domain import DesignError, compile_project
from formamill.skp_panels import box_size, candidates
from formamill.skp_selection import review_project


def cube():
    pts = list(product((0,24), (0,16), (0,0.75)))
    vertices = {i: Vertex(i,*p) for i,p in enumerate(pts)}
    pairs = [(a,b) for a,b in combinations(vertices,2) if sum(x!=y for x,y in zip(pts[a],pts[b]))==1]
    edges = {i: Edge(i,a,b) for i,(a,b) in enumerate(pairs)}
    faces = {}
    for axis in range(3):
        for k in {p[axis] for p in pts}:
            loop = [(i,1) for i,(a,b) in enumerate(pairs) if pts[a][axis]==pts[b][axis]==k]
            faces[len(faces)] = Face(len(faces), [loop])
    return Definition(id=1, name="Shelf", vertices=vertices, edges=edges, faces=faces)


def test_real_faces_required():
    d = cube()
    assert list(box_size(d)) == [24,16,0.75]
    d.faces[0] = d.faces[1]
    assert box_size(d) is None
    d = cube()
    d.edges.pop(0)
    assert box_size(d) is None
    d = cube()
    d.vertices[0] = Vertex(0,0.1,0,0)
    assert box_size(d) is None


def test_mirror_rotation_nonuniform_scale_and_explicit_selection():
    rotation = [0,-1,0,-2,0,0,0,0,1,10,5,0,1]
    shear = [1,0.25,0,0,1,0,0,0,1,0,0,0,1]
    root = Definition(id=0,name="",instances=[
        Instance(name="shelf",ref_idx=1,matrix=rotation),
        Instance(name="hidden",ref_idx=1,matrix=rotation,hidden=True),
        Instance(name="skew",ref_idx=1,matrix=shear)])
    model = SkpModel(root=root, definitions={1:cube()})
    counts, rows = candidates(model)
    assert counts["cuboids"] == 1
    row, = rows
    assert row["mirrored"] and row["axes_um"] == [1219200,406400,19050]
    scan = {"sha256":"1"*64, "source":"柜.skp", "candidates":rows}
    for selection in ({}, {"unknown":2}, {row["path"]:3}):
        with pytest.raises(DesignError):
            review_project(scan,selection)
    p = review_project(scan,{row["path"]:2})
    part, = compile_project(p)["parts"]
    assert not part["in_draft_scope"] and list(part["finished"]) == row["axes_um"]
    assert p["source_refs"][0]["panels"]["panel_0001"]["thickness_axis"] == "Z"
