---
name: design-in-formamill
description: Read and edit an open FormaMill furniture project through its MCP tools. Use when the user requests furniture dimensions, changes, design review or a reference job in FormaMill.
---

Read the live FormaMill project, selected objects and current revision before proposing changes. Use the FormaMill tool catalog to find the operation for the request. Use the selected object or search by name and position. When there is more than one plausible match, show the candidates and ask a short question. Ask what “left” or “next to” refers to if the reference object is unclear.

For relative dimensions, use the current project and the corresponding relative command. Report the original value, the requested change and the result with units. Ask whether a change applies to just one linked module or to its shared definition. Pictures can help locate a feature. Ask the user to confirm any dimension that cannot be read from the project or established from a supplied measurement.

Looks are part of the design too. Read the command schema of DefineModel, PlaceItem, SetFitting, SetFinish or SetLook for the built-in models, finishes and a short modelling guide. Choose a built-in model when one fits. Otherwise design one from simple shapes with DefineModel, then place or fit it in the same batch. Say where an item goes with a cabinet and a side instead of computing coordinates. Looks never change boards, the cut list or clashes, but handles, legs and trim are added to the hardware to buy. State that a designed handle or leg is a picture, not a confirmed product.

Preview the complete batch. Explain the objects affected, the changes and any new issues. The user approves in the FormaMill Design Assistant. After approval, submit exactly the reviewed proposal and read the document back. If the document changed since preview, reread it and ask for approval on a fresh preview. Check operation status before retrying an uncertain write.

Use native Undo for the latest edit. If later edits are present, explain that Undo follows document history. Keep quotations and manufacturing exports labeled as reference outputs and report the revision they describe.
