# FormaMill data model

A version-1 project is a JSON graph with dimensions and coordinates in integer micrometres. The native FCStd stores that graph with its content revision. Modules refer to definitions and have stable instance IDs, orthogonal placement and optional reflection. Linked copies share a definition. A detached instance keeps its instance ID and receives a separate definition.

The compiler assigns each board a stable instance/role ID, explicit local axes and origin, finished/core/blank dimensions, material, grain, batch, four edges, face signs and operation IDs. Purchased inserts are selectable geometry and excluded from wooden stock demand. Workshop outputs carry the project revision, rule set and compiler version. The manufacturing dependency digest changes when manufacturing geometry, rules or scope change. A preview swatch or language setting changes the document revision without changing that digest.

FreeCAD Part solids and their face/edge geometry fingerprints are derived from the graph. Native document transactions write the graph and geometry together. The workbench detects out-of-band geometry changes at review/export. A portable project stores a committed revision and a separate autosave snapshot in transactional SQLite with content checksums. Save uses optimistic revision checking. Native documents and SQLite files stay local.

Source measurement, screenshot, proposed joinery, reference rules and factory approval are distinct evidence. Imported sketches, titles, purchased appliances and opaque plugin data cannot infer an approved manufacturing scope. The eight draft projects link each frozen commitment to a candidate source path and image region. The current workbench allows draft review and reference output only.
