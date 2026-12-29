# FormaMill for furniture design

[简体中文](README.md) · English · [Downloads](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) · [Troubleshooting](#help) · [Connect an AI client](#llm)

Design cabinets, change dimensions, render a view and export reference lists. Start with a **600 mm** sample cabinet. FreeCAD is included. After downloading, you can practice offline without an account, coding tools or an AI key.

**Portable preview · Windows v0.1.0-preview6 · Mac v0.1.0-preview6** For design and review only. Never send these files directly to machinery.

**[Low on space or already have a USB drive?](#usb)** · [Choose a download](#choose) · [Try the sample](#sample)

## Ask ChatGPT to walk you through it

Copy the whole message below into ChatGPT. If you have already started, add what you see on the screen.

```text
https://github.com/iamsikun/formamill-desktop/blob/main/README.en.md
Read this guide and help me use FormaMill. First ask how far I got.
Give me one action at a time. Tell me what to click and what I should see, then wait.
Before downloading, help me check my system and free space. If C: is low, use another drive.
Skip AI setup. Help me change the sample cabinet to 650 mm, save it and reopen it.
```

If ChatGPT cannot read the link, paste the sections from “Choose a download” through “Save and reopen your first cabinet” into the chat.

<a id="choose"></a>

## Choose a download

| Your computer | Download one file | Next step |
| --- | --- | --- |
| Windows 10 or 11, little room on C: | [Windows portable ZIP · ~266 MiB](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-Windows-x64-portable.zip) | [Use a second drive or USB drive](#usb) |
| Windows 10 or 11, plenty of room | [Same Windows ZIP](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-Windows-x64-portable.zip) | [Open on this PC](#windows) |
| Mac with Apple silicon | [Mac disk image · ~216 MiB](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-macOS-arm64-portable.dmg) | [Open on Mac](#mac) |

**Windows** Press **Windows key + I**, then **System → About**. Under **System type**, look for **64-bit operating system, x64-based processor**. For Windows 10, check **Version** under **Windows specifications**. Try version **1809 or later**, including 22H2. Press **Windows key + E** and choose **This PC** to see free space under each drive.

**Mac** Use macOS 14 or later. Open ** → About This Mac**. Look for an Apple M-series chip. This release does not target Intel Macs, 32-bit Windows or Windows on ARM.

The Mac version was tested on an Apple silicon Mac mini. The Windows version passed automated tests on one Windows 11 PC, including editing, saving, exporting and rendering. **It has yet to run on Windows 10 or an older PC.** Try the sample first. Download from `iamsikun/formamill-desktop`. The green **Code** button and **Source code** links are for developers. If a security warning blocks you, [stop and check the download](#help).

<a id="usb"></a>

## Low on space? Use a second drive or USB drive

**Already have a prepared drive?** Plug it in, open the `FM` folder and start at step 3. The examples use `E:`. Your drive letter may change between PCs.

1. **Pick a drive you can write to.** Allow **2 GB** for setup, plus room for projects. A fast NTFS external SSD works well. Other formats may need more space. Keep existing drives as they are. You can download and extract the ZIP on another Windows PC. If using the older PC, choose **Save as** in the browser and save directly to the drive with space.
2. **Extract the whole ZIP.** Right-click `FormaMill-0.1.0-Windows-x64-portable.zip` → **Extract All…**. Enter `E:\FM`, replacing `E:` with your drive letter. Wait for extraction to finish. If you used another PC, safely eject the drive and plug it into the older one.
3. **Open the app.** Inside the extracted `FM` folder double-click **`Launch-Low-Space.cmd`**. Windows may show just **Launch-Low-Space**. The first time, a black window says **Compressing the app folder to save space**. Leave it open. This can take several minutes and the app then opens by itself. When you see **Sample project**, [try the cabinet](#sample).
4. **Use that same file next time.** This mode skips desktop shortcuts. Save your work and quit before safely ejecting the drive.

Once you can reopen the saved sample, you can remove the downloaded ZIP. Keep the whole extracted folder.

In this example, temporary files go in `E:\FormaMill-Data\Temp` and exports in `E:\FormaMill-Data\Outputs`. One export or render runs at a time. Settings, recent paths and proposal receipts stay on the PC. Windows still needs some space on its system drive.

<a id="windows"></a>

## Open on this Windows PC

Allow **2 GB** for setup. Right-click the Windows ZIP → **Extract All…**. Choose an empty folder you can write to, such as `D:\FM`. Open the extracted folder and double-click **`Launch-FormaMill.cmd`**. The first launch tries to add shortcuts to the desktop and Start menu. You can always reopen the same launcher. [Try the sample](#sample)

The extracted app takes about 630 MB. To bring that down to about 280 MB on an NTFS drive, open it with **`Launch-Low-Space.cmd`** instead, as in [step 3 above](#usb). Once your saved sample reopens, you can delete the ZIP.

<a id="mac"></a>

## Open on Mac

Allow **2 GB** for setup. The installed app takes about 690 MB. Open **`FormaMill-0.1.0-macOS-arm64-portable.dmg`** and drag **FormaMill** to **Applications**. Once copying finishes, eject the disk image. Open **FormaMill** from Applications and [try the sample](#sample). This preview has no Apple notarization ticket. If macOS blocks it, keep protections enabled and [check the download](#help).

<a id="sample"></a>

## Save and reopen your first cabinet

1. If the welcome panel appears, select **English** and **mm**, leave navigation as it is and choose **Start**.
2. Click **Sample project** at the bottom left. You should see a cabinet with one shelf.
3. **Single-click** the cabinet. On the right under **Size**, replace `600` in **W** with `650` and press **Enter**. Double-clicking switches to board editing.
4. Press **Ctrl + S** (**⌘ + S** on Mac). Save as `practice.fmill` outside the app folder, for example in `E:\My designs` or Documents. Wait for **Saved** in the top bar before quitting.
5. Launch again, click **Open file…** and choose your `practice.fmill`. Single-click the cabinet. If the width is still **650 mm**, you did it. Choosing **Sample project** again starts a fresh 600 mm cabinet.

**Dress the room** After saving, scroll down the **Library** list on the left to **Decor** or **Appliances** and click a sofa, plant or fridge to place it. Select a cabinet and open **Finish, handles and legs** on the right to choose a handle. Click **Realistic** above the drawing to see materials and shadows. None of this changes the boards or cut list, and **Undo** takes it back.

**Curious about rendering?** After saving, choose **Render** at the top. Here is the 650 mm cabinet rendered on the Mac mini. You can skip this on an older PC.

![The 650 mm practice cabinet with a single shelf](docs/manual/img/practice-650.jpg)

**Want a customer to walk through it?** In the render window choose **Explore → Tour for a customer…**. You get one HTML file. In a browser, people can walk around the room and change the lights and finishes. They can send their choices back, and you decide whether to use them. If you only have a SketchUp file, choose **Photograph SketchUp file…** on the start page to take photos or make a tour. Walking needs a working graphics card on the PC that makes the file. Without one, the file holds photos only. The [rendering guide](docs/rendering.md#客户漫游) (in Chinese) covers opening tours on an iPhone and what to check before sending one.

<a id="help"></a>

## Troubleshooting

| What you see | What to do |
| --- | --- |
| Missing download | Open the page for [Windows](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) or [Mac](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) and expand **Assets**. Look for the name ending in `Windows-x64-portable.zip` or `macOS-arm64-portable.dmg`. |
| Only `Install-FormaMill.cmd` or `FormaMill-Windows-x64.zip` | These belong to the older installer. Even when started from USB it uses the system drive. Keep your projects and get the portable download above. |
| Missing launcher or FreeCAD | Extract the whole ZIP. The launcher should be next to `engine`, `root` and `site`. Keep these together and run from the extracted folder. |
| `Compressing the app folder to save space` stays on screen | This is normal the first time. Keep the window open and wait for the app. An older PC can take several minutes. |
| `FormaMill needs Windows 10 version 1809 or later` | This Windows version is too old. Run Windows Update and try again, or use another PC. |
| Disk full or unable to create a folder | Check space and write access on the destination drive. Try a new empty folder. Keep the original drawings. |
| Security block, corrupted file or checksum mismatch | Stop. Ask a trusted technician to check the source and checksums for [Windows](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) ([SHA-256](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/SHA256SUMS.txt)) or [Mac](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) ([SHA-256](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/SHA256SUMS.txt)). Keep system protections enabled. |
| No size fields | Choose **Design** at the top and single-click the cabinet. If needed, choose **Settings → Reset workspace**. |
| Save failed | Leave the project open. Click its name at the top → **Save As…**. Pick a writable drive with enough space and use a new filename. |

When asking for help, give your OS, the step you reached and the exact error text with private details removed. Keep customer drawings, keys, pairing files and identifying screenshots out of chat and public issues.

<details>
<summary>Offline use, updates, removal and illustrated manual</summary>

- **Offline use** Download one file on a connected machine. On Windows you can move the entire extracted folder. The sample needs no separate FreeCAD or AI downloads.
- **Update** Back up projects and quit. On Windows, extract the new version into a fresh folder and keep the sibling `FormaMill-Data` folder. Check your projects before deleting the old app. Back up the previous app first on Mac.
- **Remove** Quit the program, remove the app folder or Mac app and discard unused shortcuts. Keep your projects and exports. Preferences and proposal receipts remain. API keys saved for the built-in assistant in Preview 6 or earlier also remain. Remove entries starting with `FormaMill.Model:` in Keychain Access or Windows Credential Manager.
- **Specialist CAD tools** To save space, the Windows and Mac versions leave out some of FreeCAD’s own tools: stress simulation (FEM), CNC toolpaths (CAM), buildings (BIM), OpenSCAD, Robot, Reverse Engineering and the Addon Manager. FormaMill’s cabinet design, export and rendering work without them. If you need one, install [FreeCAD](https://www.freecad.org/downloads.php) separately.
- **Illustrated manual** Open `FormaMill User Manual/index.html` in the extracted Windows folder or on the Mac disk image. Start at chapter 3. Use this README for current setup instructions.

</details>

### Notes for ChatGPT and other assistants

If someone sends just the link, ask in their language whether they are starting fresh, have a prepared drive or are stuck at a particular step. Give one action, describe the expected screen and wait for a reply. Check existing filenames before downloading. Confirm the platform, version, drive letter and free space. Explain the testing limits before a Windows trial. Stop on unsupported systems.

In ordinary chat, guide clicks. Skip code, shell commands, models and pairing unless requested. With local control, explain sources, destination and shortcut changes, ask for consent and verify this release’s SHA-256 before running anything. Keep secrets and drawings private, leave security controls in place and keep ports closed. Confirm success only after the saved sample reopens at 650 mm.

<a id="llm"></a>

## Optional · Connect Claude Code, Codex or another AI client

FormaMill has no AI model of its own and needs no API key. An agent you already use connects through MCP, reads the open project and proposes changes. You approve each change in FormaMill. A ChatGPT walkthrough only needs this link.

<details>
<summary>Show Windows client pairing instructions (MCP)</summary>

1. Open a fresh sample and choose **Settings → AI clients… → Connect an AI client…**. Select a private local folder and explicitly choose **Read only** for the first trial. Keep the project open.
2. Open the generated `FormaMill-connect-…` folder. In a local STDIO client, add a server using the exact `command`, individual `args` and optional `env` from `codex-mcp.toml`. For [Codex](https://developers.openai.com/codex/mcp/), merge its complete `[mcp_servers.formamill]` entry and related settings into `%USERPROFILE%\.codex\config.toml`. Preserve other entries and avoid duplicate sections. Claude Code can use the generated `claude-code.json`.
3. Reload the client, check that FormaMill tools appear and ask “Read the open FormaMill project and report the cabinet width without changing anything.” Expect **600 mm**. Read-only access can still send data to the client’s provider. Check authorization first.
4. To edit, pair again with **Read and propose changes**. Review and approve inside FormaMill, then ask the client to submit the approved change. Closing the project or choosing **Disconnect clients** invalidates the pairing. Replace the old entry when pairing again.

Ordinary web chat cannot open a local pairing file. Remote access requires administrator setup for HTTPS and OAuth as covered in [the remote guide](docs/agent-remote.md). Keep pairing files private and ports closed. See [the client guide](docs/agent-clients.md) for more clients.

**Connection problems** — Check that the project is still open and paired, reload the client, and confirm that the FormaMill tools appear. If a tool reports `NOT_PAIRED` or `NOT_CONNECTED`, pair again and replace the old entry.

</details>

[AI client guide (中文)](AI.md) · [Client pairing](docs/agent-clients.md) · [Rendering (中文)](docs/rendering.md)

## Development and verification

[Portable builds and test coverage](docs/portable.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Source offer](docs/SOURCE-OFFER.md)

With Git, uv and Python 3.11–3.13, run `uv run --frozen --extra mcp python -m pytest -q` at the repository root. Some tests require Windows or a private sample. Keep customer data, keys and audit records out of Git.
