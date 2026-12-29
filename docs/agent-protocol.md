# FormaMill design tools v1

The [architecture decision](adr/ADR-002-design-assistant.md) records the authority, validation and rollout choices. `formamill.agent_service.tool_catalog()` supplies the versioned wire schemas. Tool responses use `{"ok":true,"data":{...}}` or `{"ok":false,"error":{"code":"...","message":"...","retryable":true}}`. MCP includes a text fallback; proposal drawings and small artifacts may include an image. Programmatic dimensions use integer micrometres; command inputs use explicit `mm`, `cm` or `in`.

- Call `documents` and `summary` for the live document ID, semantic project ID, revision and sequence. Use `selection`, `object_details`, and `resolve` for target selection and relationships. Authorization binds a particular open instance and semantic project. Closing the document, even if reopened from the same file, invalidates its scope. `create_project` starts a new project: the operator approves the name once, the client repeats the identical call, and the same connection can then work in both projects. A client paired with no project open can only ask for one.
- Send those four binding fields with `preview` and a typed command batch. One batch holds up to 1,000 commands, so send a whole cabinet or room as one change to approve; an invalid command is reported by its position, name and field. The preview describes exact commands, changed fields, affected instances and boards, issue deltas, measurements and commit eligibility. A proposal expires after 15 minutes. It is a candidate snapshot independent of the FreeCAD undo history.
- Confirm in the trusted Dock, then call `commit` with the proposal ID and a client-generated idempotency key. Confirmation is tied to the immutable proposal. For an external action such as Undo or export, the first call can return `APPROVAL_REQUIRED`. After the operator approves, retry the exact request. No tool accepts consent text or allows arbitrary paths or scripts.
- A repeated commit for the same owner, proposal and key returns the persisted application receipt, even after Undo. Using that key with different parameters fails. Native geometry and binding are verified again at commit. If response delivery fails, call `operation_status` with the same key. If an intent exists without a durable result, the service can reconcile a matching marker and revision in the native document. Otherwise the status remains unknown; inspect the document before deciding whether to create a new proposal.
- `application`, `autosave` and `native_save` distinguish in-memory transaction and disk outcomes. `retry_save` reattempts portable autosave for the current bound revision. `save` writes only a destination already assigned in the desktop. Undo uses FreeCAD native history and can guard against undoing a later edit by taking the original operation key.
- `review`, `bill` and `quote` verify native geometry. `bill` with `include: ["drilling", "nesting"]` also returns every hole, and the saw and router layouts with yield per sheet and material, part positions and offcuts. Add `proposal` to read the same for your own preview before asking for approval. A client may propose `SetJoineryPreset` (`cam_dowel`, `dowel` or `screw`); drilling sizes, construction rules and the router profile are set only in the desktop. `render` and `export_job` start background workers from a revision snapshot. Use `operation_status` to get their artifact IDs and `read_artifact` for the file, size, SHA-256, revision and stale status. Workers may be canceled. The client receives bytes, not workstation paths.
- The native service is single threaded. Bridge HTTP is authenticated on loopback and queues work to Qt. MCP initialization and disconnection never grant project access. Use the [local instructions](agent-clients.md) or [remote deployment instructions](agent-remote.md) for transport.

For local development, install the optional locked SDK with `uv sync --frozen --extra mcp`. The packaged MCP sidecar uses the bundled Python runtime and SDK. FormaMill itself contains no model client.

## Cabinets

`Insert` adds a cabinet; these commands shape it. `command_schema` gives the exact fields.

- `SetFront` with `mixed` puts a drawer bank above or below the doors, with a fixed shelf between them.
- `SetDivider` adds an upright. `SetRail` adds a hanging rail. `AddShelf`, `SetShelfHeight` and `SetRail` take a `bay`, counted from 1 at the left; 0 is the full width.
- `SetCorner` makes an L-shaped corner with a folding pair of doors, or a blind corner. `Insert` takes `corner` and `corner_size` directly. An L corner has its walls at the left and the back; `Mirror` turns it into a right-hand corner.
- `SetMaterial` and `SetHardware` accept the starter catalogue of real boards, hinges and slides. Every entry is reference data: it sizes the drawer box and names the item to buy, and the shop still confirms it. Both nesting layouts cut a catalogue board from its maker's sheet size and grain; every other board uses the project's sheet. `bill` gives the `size` of each sheet.
- With `SetRoom`, `review` warns when the cabinets are wider than the wall, higher than the ceiling or in front of a door or window.

## Photographs of a revision

Pass the four fields from `summary` and an optional `settings` object to `render`. Omitting settings selects a daylight overview, front elevation and detail at 1920 × 1080. For one vertical showroom image, use the following settings.

```json
{
  "preset": "boutique",
  "views": ["overview"],
  "aspect": "4:5",
  "quality": "standard",
  "product_mask": true,
  "finishes": [{"target": "fronts", "finish": "walnut", "roughness": 0.32}]
}
```

1. Validate the target IDs against the active design. The [photography guide](rendering.md) lists supported presets, fields and ranges. The wire schema excludes paths, user textures, upload destinations and worker arguments.
2. On `APPROVAL_REQUIRED`, let the user review the exact request in FormaMill. After approval, retry the identical request once using the same connection identity. A changed revision or different settings require a new review. Do not poll by launching more renders.
3. Poll `operation_status` with the returned `operation` until ready, failed or canceled. Report stale results as previous revisions. The initiating client can `cancel` its own active task.
4. Use `read_artifact` with the returned opaque `artifact` ID. One read returns a whole file of up to 4 MiB, and a picture arrives as an MCP image; the text result never repeats its bytes. For a larger file, read again from `next_offset` until it is null, join the parts and verify the SHA-256. `length` asks for less. The optional `*-mask.png` covers the product including glass. If `*-foreground.png` is also present, use it for staging with props. White pixels must be preserved. These are grayscale coverage images, not an image editor's alpha-channel convention.

### Look before you propose

`look` draws one small local picture so that a model can see a design and correct it before the operator reads a proposal.

- Pass the four binding fields, an optional `settings` object as in `render`, and optional `commands`. The commands are tried on a copy. Nothing reaches the open document, and commands that change manufacturing scope are refused.
- The first call returns `APPROVAL_REQUIRED`. One approval allows several drafts for this connection, 10 by default and at most 30 with `drafts`. The approval card shows the number, the status bar shows how many are left, and **Stop** takes them back at once. The budget ends with the connection. `render` and `export_job` still need an approval each.
- Poll `operation_status`, then `read_artifact` on the `-labels.jpg`. Its numbers match the `facts` in the status, which also hold measured problems: burnt or black areas, a product that is too small or cut off, items through cabinets and blocked doors.
- Improve at most three times and keep the better round. Then use `preview` as usual. Only the latest drafts are kept, and all are deleted when FormaMill closes.

A project can also hold a room, lights, saved cameras, a customer tour and house rules. `SetRoom`, `SetLight`, `SetCamera`, `SetPlace`, `SetTour`, `RemoveStaging` and `SetRule` are ordinary commands: they go through `preview`, approval and Undo. A design that breaks a house rule is reported with the other issues. `SetPlace` turns a saved camera into a stop of the tour with a name and one sentence. `SetTour` sets the title, the order and the finishes a customer may change.

### Materials

`SetFinish` takes a listed finish or the ID of a material. `command_schema` for a visual command lists the built-in materials and those of the project. When none fits, `DefineMaterial` makes one from a short recipe: a base pattern, two colours, and numbers for size, gloss, relief, contrast, detail and direction. It goes through `preview`, approval and Undo, and never changes a board. Use `look` with both commands to see it on the design first. `RemoveMaterial` takes away one that is not in use.

A recipe holds no file, link or product. Every material made this way is marked as a visual idea. Only the operator can add a supplier's picture or say which product can be ordered.

The optional `aisle` view uses a level wide-angle camera between two facing runs of tall cabinets. It requires a clear passage and cannot be combined with a single-cabinet or part focus. The application's design-view orientation is a local-only setting.

Styling never commits an edit. The desktop can composite an imported empty room offline. FormaMill makes no request to an image service.
