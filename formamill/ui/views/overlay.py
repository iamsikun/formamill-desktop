"""Coin3D overlays in the 3D view: staged-edit and proposal envelopes, old outlines, dimension labels and issue markers.

Every overlay sits under an UNPICKABLE pick style, so picking ignores it (UI0). Previews are boxes of the compiled
parts' finished sizes: an *envelope* preview, never a claim about holes, edges or nesting. Lengths are integer
micrometres in, millimetres in the scene.
"""
from __future__ import annotations

import FreeCADGui as Gui

from .. import tokens
from . import theme

LAYERS = ("model", "selection", "old", "preview", "labels", "markers")


def corners(row):
    """The eight corners of a compiled part's finished box, in millimetres."""
    result = []
    for i in range(8):
        point = [o + sum(row["finished"][k] * v for k, v in enumerate(column) if i & (1 << k))
                 for o, column in zip(row["origin"], zip(*row["axes"]))]
        result.append(tuple(v / 1000 for v in point))
    return result


EDGES = [(a, a | k) for a in range(8) for k in (1, 2, 4) if not a & k]


def bounds(rows):
    pts = [c for row in rows for c in corners(row)]
    if not pts:
        return None
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


class Overlay:
    def __init__(self):
        self.root = None
        self.layers = {}
        self.graph = None
        self.model_key = None        # what the "model" layer shows; None when it is empty

    def holds(self, key):
        """Whether the model layer of the view on screen already shows ``key`` (each document has its own view)."""
        return self.model_key == key and self._ensure() is not None and self.model_key == key

    def _coin(self):
        from pivy import coin
        return coin

    def _ensure(self):
        coin = self._coin()
        gui = Gui.ActiveDocument
        view = gui.activeView() if gui else None
        if view is None or not hasattr(view, "getSceneGraph"):
            return None
        graph = view.getSceneGraph()
        # getSceneGraph() returns a new wrapper on every call; ask the graph whether our root is still attached.
        attached = self.root is not None and graph.findChild(self.root) >= 0
        # Only one overlay root may exist: any other node with our name is a stale root whose old outlines and
        # labels would stay on screen (and overlap the current ones).
        for i in reversed(range(graph.getNumChildren())):
            child = graph.getChild(i)
            if child.getName() == "FormaMillOverlay" and not (attached and graph.findChild(self.root) == i):
                graph.removeChild(i)
        if attached:
            self.graph = graph
            return coin
        if self.root is not None and self.graph is not None:
            try:
                self.graph.removeChild(self.root)
            except Exception:
                pass
        self.root = coin.SoSeparator()
        self.root.setName("FormaMillOverlay")
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        self.root.addChild(pick)
        self.layers = {}
        self.model_key = None
        for name in LAYERS:
            layer = coin.SoSeparator()
            self.root.addChild(layer)
            self.layers[name] = layer
        graph.addChild(self.root)
        self.graph = graph
        return coin

    def clear(self, *names):
        for name in names or LAYERS:
            layer = self.layers.get(name)
            if layer is not None:
                layer.removeAllChildren()

    def detach(self):
        if self.root is not None and self.graph is not None:
            try:
                self.graph.removeChild(self.root)
            except Exception:
                pass
        self.root, self.graph, self.layers, self.model_key = None, None, {}, None

    def _style(self, coin, role, dashed, width=1.6):
        sep = coin.SoSeparator()
        style = coin.SoDrawStyle()
        style.lineWidth = width * 2      # Retina; Coin line widths are in device pixels
        if dashed:
            style.linePattern = 0xF0F0
        colour = coin.SoBaseColor()
        colour.rgb = tokens.coin_rgb(theme.current_theme(), role)
        sep.addChild(style)
        sep.addChild(colour)
        return sep

    def boxes(self, rows, *, layer="preview", role="prop", dashed=True, fill=False):
        """Outline (and lightly fill) each part's finished box."""
        coin = self._ensure()
        if coin is None:
            return 0
        self.clear(layer)
        sep = self._style(coin, role, dashed)
        for row in rows[:2000]:
            pts = corners(row)
            coords = coin.SoCoordinate3()
            line_pts = []
            for a, b in EDGES:
                line_pts += [pts[a], pts[b]]
            coords.point.setValues(0, len(line_pts), line_pts)
            lines = coin.SoLineSet()
            lines.numVertices.setValues(0, len(EDGES), [2] * len(EDGES))
            part = coin.SoSeparator()
            part.addChild(coords)
            part.addChild(lines)
            sep.addChild(part)
            if fill:
                material = coin.SoMaterial()
                material.diffuseColor = tokens.coin_rgb(theme.current_theme(), role)
                material.transparency = 0.82
                faces = coin.SoIndexedFaceSet()
                fc = coin.SoCoordinate3()
                fc.point.setValues(0, 8, pts)
                quads = [0, 1, 3, 2, -1, 4, 6, 7, 5, -1, 0, 4, 5, 1, -1, 2, 3, 7, 6, -1, 0, 2, 6, 4, -1, 1, 5, 7, 3, -1]
                faces.coordIndex.setValues(0, len(quads), quads)
                box = coin.SoSeparator()
                box.addChild(material)
                box.addChild(fc)
                box.addChild(faces)
                sep.addChild(box)
        self.layers[layer].addChild(sep)
        return len(rows)

    def model(self, batches):
        """Draw finishes, fittings and decor in front of the engine's boards. The light is already in the colours, so
        this is static geometry the graphics card keeps: turning the view costs no Python."""
        coin = self._ensure()
        if coin is None:
            return 0
        self.clear("model")
        root = coin.SoSeparator()
        offset = coin.SoPolygonOffset()  # ours covers the engine's face of the same board instead of flickering with it
        offset.factor, offset.units = -1.0, -1.0
        unlit = coin.SoLightModel()
        unlit.model = coin.SoLightModel.BASE_COLOR
        root.addChild(offset)
        root.addChild(unlit)
        for batch in batches:
            from ...live import texture
            group = coin.SoSeparator()
            if batch["floor"]:           # seen from below, the floor disappears
                hints = coin.SoShapeHints()
                hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
                hints.shapeType = coin.SoShapeHints.SOLID
                group.addChild(hints)
            count = len(batch["points"])
            data = coin.SoVertexProperty()
            data.vertex.setValues(0, count, batch["points"].tolist())
            c = batch["colours"]
            packed = (c[:, 0] << 24) | (c[:, 1] << 16) | (c[:, 2] << 8) | 255
            data.orderedRGBA.setValues(0, count, packed.view("int32").tolist())      # pivy reads a C long: 32 bits on Windows
            data.materialBinding = coin.SoVertexProperty.PER_VERTEX
            if batch["uv"] is not None:
                width, height, pixels = texture(batch["surface"])
                image = coin.SoTexture2()
                image.image.setValue(coin.SbVec2s(width, height), 3, pixels)
                image.model = coin.SoTexture2.MODULATE
                group.addChild(image)
                data.texCoord.setValues(0, count, batch["uv"].tolist())
            faces = coin.SoFaceSet()
            faces.numVertices.setValues(0, count // 3, [3] * (count // 3))
            faces.vertexProperty = data
            group.addChild(faces)
            root.addChild(group)
        self.layers["model"].addChild(root)
        return len(batches)

    def dimension(self, start, end, text_value, *, offset=40, role="text", size=13, layer="labels", kind="x"):
        """A dimension label between two points (mm), drawn by the engine's SoDatumLabel."""
        coin = self._ensure()
        if coin is None:
            return
        datum = coin.SoType.fromName("SoDatumLabel")
        if datum.isBad():
            return
        label = datum.createInstance()
        label.string.setValue(text_value)
        label.textColor.setValue(*tokens.coin_rgb(theme.current_theme(), role))
        label.pnts.setValues(0, 2, [tuple(start), tuple(end)])
        label.datumtype.setValue({"x": 1, "y": 2, "dist": 0}[kind])
        label.param1.setValue(offset)
        label.size.setValue(size * 2)
        sep = coin.SoSeparator()
        sep.addChild(label)
        self.layers[layer].addChild(sep)

    def marker(self, point, text_value, *, role="warn", layer="markers"):
        """A numbered issue marker at a point (mm)."""
        coin = self._ensure()
        if coin is None:
            return
        sep = coin.SoSeparator()
        colour = coin.SoBaseColor()
        colour.rgb = tokens.coin_rgb(theme.current_theme(), role)
        tr = coin.SoTranslation()
        tr.translation = tuple(point)
        font = coin.SoFont()
        font.size = 22
        font.name = "Helvetica-Bold"
        label = coin.SoText2()
        label.string = text_value
        sep.addChild(colour)
        sep.addChild(tr)
        sep.addChild(font)
        sep.addChild(label)
        self.layers[layer].addChild(sep)

    def counts(self):
        return {name: (layer.getNumChildren() if layer is not None else 0) for name, layer in self.layers.items()}
