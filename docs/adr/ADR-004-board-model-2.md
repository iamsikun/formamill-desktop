# ADR-004: Six-face boards, shaped outlines and milled operations

Status: accepted for implementation, 2026-11-15. This is milestone M1 of `docs/MAKE-REPLACEMENT-PLAN.md`. It extends `docs/data-model.md`.

## Context

The split-order and production software FormaMill is replacing (云熙设计拆单 / 云熙柜体生产) machines several things the reference model could not express:

- cam and dowel bores in board **edges**;
- shaped parts such as rounded corners, L-shapes and sink cut-outs;
- handle grooves and other **milled** features;
- **bending kerfs** for curved panels.

The reference model allowed only rectangular boards, plus holes, grooves and openings on the front and back faces.

## Decision

All additions are optional keys. A project that does not use them compiles to byte-identical output: the golden and audit suites are unchanged.

1. **Edge faces.** An operation's `face` may be `x_min`, `x_max`, `y_min` or `y_max`, as well as `front` and `back`.
   - On an edge, only `blind_hole` is allowed.
   - `at = [along, height]`:
     - *along* is measured along the edge in board-local x (for `y_*` edges) or y (for `x_*` edges);
     - *height* is measured up from the back face.
   - `depth` runs inward, perpendicular to the edge.
   - Validation:
     - the bore must stay inside the edge length and the board thickness;
     - the depth must stop short of the opposite edge (`BLIND_DEPTH_REACHES_OTHER_FACE`).
2. **Path operations** on `front`/`back`:
   - `pocket`: a closed `path` cleared to `depth` (< thickness).
   - `mill_path`: a tool-centre `path` (open or `closed`), with `tool_diameter`, `side` = `on`/`left`/`right`, and a depth of up to the full thickness. A closed through path mills a cut-out.
3. **`kerf_slots`.** `count` parallel slots running along local `axis`, starting at `start` on the other axis. Each slot is `width` wide, slots are `pitch` apart, and each is cut to `depth` (< thickness).
4. **Shaped outlines.** A definition may carry `board_outlines: {role: {path, cutouts}}`.
   - The outline must fill the board's finished x-by-y envelope exactly, so nesting and edge sizing keep using the rectangle.
   - Outlines and cut-outs must be simple, closed regions. Cut-outs must lie inside the outline and must not overlap each other.
   - Face operations on a shaped board must sit on material (`OPERATION_OUT_OF_BOUNDS` otherwise).
   - An outline naming a role that does not exist is reported as `OUTLINE_TARGET_MISSING`.
5. **Paths** are lists of integer vertices:
   - `[x, y]` starts a straight segment;
   - `[x, y, mx, my]` starts a circular arc through the integer point `(mx, my)`.

   This three-point form keeps rule G1: no floats are stored. Exporters convert it to DXF bulges. `formamill/geometry.py` holds the exact arc centre, extents, tessellation and mirroring.
6. **Edge band class.** An edge rule may carry `class: thick|thin` (厚封边 / 薄封边) for BOM totals.
7. **Mirroring** keeps every frame right-handed, as before:
   - `x_min`/`x_max` edge holes swap edges;
   - `y_*` edge holes reverse their along-coordinate;
   - paths and outlines are reflected with their winding kept;
   - y-axis kerfs move their start.

   The pre-mirror values are kept in `definition_face`, `definition_at`, `definition_path` and `definition_start`. A world-reflection oracle (`tests/test_board_model2.py`) checks every edge bore under all four quarter turns.

## Consequences

- Exports gain the new layers:
  - `FM_<FACE>_BLIND_HOLE` for edge holes, drawn in plan as the bore axis, with diameter and height in XDATA;
  - `FM_<FACE>_POCKET` and `FM_<FACE>_MILL_PATH`;
  - `FM_<FACE>_KERF_SLOTS`;
  - `FM_CUTOUT`.

  Shaped finished outlines are drawn with bulges. FreeCAD solids extrude the outline and cut every new operation.
- Rectangle-based nesting still uses the finished envelope. True-shape nesting is plan item P2.
- **Fixed while doing this:** the DXF writer stamped a creation time when a document was created. Only saving was frozen, so two builds of one revision were not byte-identical (G3). Metadata is now frozen for the whole DXF build.
- The assistant's `SetMachining` command still creates face operations only. Edge and path operations come from the joinery engine (M3) and from imports (M7).
