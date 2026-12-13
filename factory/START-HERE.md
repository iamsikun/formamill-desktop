# FormaMill factory verification pack

**Current classification: reference review. No production route is authorized.**

Copy `templates/` into a private folder for your shop and name the folder with the shop and date. Enter the actual machine, software, materials and rules in the files. Leave unknown fields blank. Put photos, drawings and accepted examples in the same folder. Keep original order records and customer designs inside the shop.

## 1. Source and construction review

List every cabinet group in the reference layouts in `scope-decisions.csv`, one row each. The owner or joinery lead reviews each row alongside the draft projects and their original images. Mark the selected SKP by SHA-256, layout location and instance path. Confirm the screen dimensions against the selected model or a site measurement, and resolve any conflicting candidate dimensions. Record why each purchased or reference object is outside manufacturing. Enter final board thicknesses, opening clearances, fasteners, edge tape and allowances in `materials.csv`, `hardware.csv` and `construction.md`.

A reference layout can leave blanks that do not fit the sheet stock unplaced. For each one, record the actual approved stock item and usable machine or saw capacity, or supply an approved construction revision. Recheck the resulting job and layout.

## 2. Accepted examples and actual route

The qualified machine operator completes `machine-profile.md` and provides a known-good source input, native CAM project/export and accepted controller or saw output from an already produced order. Attach software version screenshots, machine nameplate, work origin and feed side, positive axes, unit, operations and supported faces, actual tooling, hold-down and shop tolerances. Use the drawings and operations JSON in the reference job to discuss the mapping. The reference DXF and cut tree are review files. The final cut route uses a validated adapter for the exact shop profile.

Run a representative order through the target CAM. Record each operation in `cam-steps.csv`, including all tooling, setup and strategy choices. For R-03, counts for cabinet redrawing, part redrawing/resize, hole or groove redrawing/move, and legacy software supplementation must each be zero. Export CAM entity metadata or transcribe it directly from the target software into `cam-parts.csv` and `cam-operations.csv`, preserving source IDs and attaching the native evidence. A transcribed list records what was read in CAM. Do the readback after actual import.

`python3 factory_reconcile.py job.zip cam-parts.csv cam-operations.csv` from the unpacked verification pack compares IDs, dimensions, face, type, positions, widths/diameters and depths. The tool checks digital agreement to 0.1 mm. Apply shop-defined physical tolerances to measured cuts. Unsupported operations require explicit shop routing and evidence and remain open during the reference stage.

## 3. Historical comparison

List 20 real, successfully produced historical orders in `history.csv`. For each row, link the original approved work order (`approved_source`), the original cut, edge, hardware, machining and routing records (`legacy_records`, which can be a ZIP), and the order-specific record of successful production or delivery (`production_evidence`). Export the corresponding FormaMill job under the shop-approved material, hardware and construction rules. Link its ZIP under `new_job`. In `approved-rules.csv`, enter the job's `rules_version` from its manifest and link the shop's catalogs, construction rules and approval. Keep these files inside the private folder and use paths relative to it.

For each order, copy `templates/history/` into a separate folder and enter that folder's path in `legacy_folder`. A shop reviewer copies values from the original records into these tables. Use stable board, operation and item IDs for corresponding records and retain the old-to-new ID mapping alongside the original records. Give legacy-only items their own distinct IDs so they appear in the report. Match board local axes before transcribing dimensions or face coordinates. Use decimal millimeters, one board instance per row when possible, and include both hardware and bought-in components in `purchasing.csv`. Keep the header in a table with zero items. Leave an unknown measurement open in the review log until it can be read from the original. Do not substitute the shadow job's value for missing legacy data.

- `edges.csv` has a row for each edge that receives banding. Use `x_min`, `x_max`, `y_min` or `y_max`. Copy the tape SKU, nominal thickness and net deduction used in the old cut list.
- `operations.csv` uses `front` and `back` for the board faces and the local XY convention documented in the new job. `size_x_mm` is the diameter for round features. Leave `size_y_mm` empty for those features.
- `steps.csv` captures the historical routing per board. Use stage `cut` with feature `blank`, `edge` with the named edge, and `machine` with the operation ID. Enter a face for a face-dependent step. Keep additional shop stages such as manual assembly or outsourced work as their own rows. The checker derives the new cut, edge and machining stages from the new job and surfaces stages missing from it. This stage comparison does not verify the actual machine route or the order of setups.

From the unpacked pack, run `python3 factory_history.py /path/to/private-evidence > history-review.json` with Python 3.11 or later. This compares finished, core and blank dimensions, quantities, material and grain, each edge, operations and their faces, procurement and steps. Review the reported deltas and job validation issues. The 0.1 mm digital comparison is separate from measured shop tolerances. The checker does not need CAM, and the order data stays in the private folder.

After the shop accepts a difference, copy the exact `difference_id` into the order's `differences.csv` with the explanation and a relative path to the dated, signed evidence. Have the shop include the ID on the signed record. Re-run the checker to see which discrepancies still lack a submitted decision. Changed evidence, legacy tables, rules or job bytes produce new IDs. The checker hashes and locates the files. The factory lead verifies the signatures and the authenticity of the supplied records. The first order can establish the comparison method. R-02 requires all 20, approved rules and zero unexplained manufacturing differences.

## 4. Operators and sales review

After up to 30 minutes of shared training, each of two target English-speaking users independently completes four tasks listed in `operator-tasks.csv`. Record start/end and any assistance. At least seven of eight runs must finish within 15 minutes without developer operation or Chinese explanation. Compare legacy time with matched scope; exclude initial download and offline rendering wait, and record migration/setup separately.

The sales or factory approver scores the chosen layouts using `render-review.csv`. Record 1–5 for composition, light, material scale, cabinet legibility and usefulness for customer review. Pass requires mean at least 4/5 and no score below 3.

## 5. Coupon, first article and orders

After approving the profile and actual adapter, the machine operator checks native CAM preview and setup. Confirm units, origin, clamps, stock, tool list, approach and machining faces. Verify cut outlines, blind and through holes, grooves, face and handedness, and routing for unsupported processes. The software supplies a separate reference coupon job showing these operation types and explicitly retaining the unsupported side operation. Use the measured shop process and authorized CAM configuration before machining any shop coupon. Record the coupon and first cabinet in `coupon-and-first-article.csv`. Match every entry to exact project, rules, adapter and machine-profile versions with actual evidence files.

Record five consecutive real orders in `production-orders.csv`, with assembly checks, delivery, time, stock yield, rework and fallback records. For revisions of manufacturing rules or adapters, mark prior affected evidence stale and rerun the affected tests. Attach signed decisions and operator identities. The evidence checker provides reconciliation results; the shop owns approval.

## Shaped panel readback

For a shaped board, add `--vertices cam-vertices.csv` to the comparison command. Give each vertex an ID in source order starting at 1. Use `<part_id>/outline/1`, `<part_id>/cutout_1/1` and `<operation_id>/path/1`. Record the vertex XY in millimetres. For an arc to the next point, also record the XY of the point midway along the arc. Leave both arc fields empty for a straight segment. Do not repeat the first vertex at the end. Align the start point, traversal and frame using the approved drawing before comparison. An equivalent contour split into different segments needs manual review.

Record a pocket's face and depth in cam-operations.csv and its path in cam-vertices.csv. For mill paths include tool diameter, side and closed (true or false). For kerf slots include axis, start, pitch, count and width. A numerical pass covers the recorded fields only. Verify stock, grain, edges, handedness and setup separately. Record equipment details privately in the machine profile template.
