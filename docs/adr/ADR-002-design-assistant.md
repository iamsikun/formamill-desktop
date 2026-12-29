# ADR-002: Live design assistant

Status: accepted for implementation, 2026-11-11.

FreeCAD owns the open design. The command kernel builds and validates a candidate graph from a copy. A proposal contains canonical commands, the exact compiled revision and an edit sequence, a field and issue diff, and an opaque ID. The host verifies native geometry before the transaction and verifies the resulting geometry inside it. A saved file is a snapshot, never a substitute for the open document. Unit conversion and relative arithmetic live in the kernel. Issue comparisons use stable identities, occurrence counts and severity.

A Qt queue runs document operations serially. Models run outside that queue and use the same typed commands as local tools. A trusted Dock can approve a particular proposal. Transport authentication establishes a client identity; tool arguments cannot grant approval. The local connection is disabled until the operator starts it. Each connection has a separate scope. Model configuration, conversation state and operation receipts stay outside manufacturing data.

Before writing a native transaction, persist the idempotency intent. Record a completed application before attempting autosave. An unresolved intent is an unknown result; do not replay it automatically. Return the original receipt on duplicate calls, including after Undo. Treat native save, portable save and external artifact publication as separate outcomes. Undo and Redo use FreeCAD history.

Amendment, 2026-12-28: drafts. A model that cannot see its design cannot improve it, and an approval for every small picture would stop it after each try. One approval in the Dock therefore allows a limited number of `look` drafts for one connection: 10 by default, never more than 30. The count is always visible and can be withdrawn. A draft is drawn on this computer from the open design or from a copy with trial commands. It never writes the project, is not a manufacturing record and is deleted afterwards. Every change to the design, every full render and every export still needs its own approval.

Amendment, 2026-12-28: no built-in model. The desktop no longer contains a model client, provider settings, stored API keys, a chat or online image generation. Agents such as Claude Code and Codex connect over MCP. The Dock keeps the bridge, pairing, approval cards, receipts and Undo. The former checks that compared a model's numbers with the user's own words applied only to the built-in chat, so the approval card is now the one gate for a client's edit. The references to model providers above and below describe the original design.

Implementation and acceptance order:

1. Freeze the cases in `fixtures/agent/acceptance.json`. Build the command kernel, native state and Qt queue, Dock, and a local MCP round trip. Exercise the actual FreeCAD document, read back geometry and Undo.
2. Extend command coverage, model providers and conversation recovery. Preserve the existing S-07 fixture and run both language sets and negatives. Run provider contracts and real models separately.
3. Add authenticated client onboarding, remote pairing and resources. Verify each client independently; distinguish SDK-level tests from a real chat.
4. Package both platforms, run the macOS cold start and record what needs a Windows machine, accounts or deployment access.

Workspace at start: existing changes in `desktop/FormaMill/InitGui.py`, three launch files in `desktop/packaging/`, `docs/operator-manual.md`, `formamill/freecad_host.py`, `formamill/workbench.py`, `tools/operator_workflow.FCMacro`, and `tools/package_desktop.sh`; untracked desktop assets, `formamill/desktop_locale.py`, `output/`, and `tools/desktop_brand_assets.py`. Preserve these changes.
