# FormaMill Desktop for furniture design

[简体中文](README.md) · English · [Download Windows setup](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/Install-FormaMill.cmd) · [Connect an LLM](#llm)

Design cabinets, adjust panels, render a scene and export reference lists. **Windows x64 · v0.1.0-preview1**. Core features work offline without a GitHub account, developer tools or AI key. Use this preview for design and review only. Do not send its output directly to machinery.

## Check your computer

Press **Win + R**, type `winver` and check the version. In **Settings → System → About**, look for **64-bit operating system, x64-based processor**. This package does not target 32-bit Windows, ARM or macOS.

| System | What to expect |
| --- | --- |
| Windows 11 x64 | Download, installation, sample creation, save and reopen tested |
| Windows 10 x64, version 1809 or later | Trial only. Test on one PC first, preferably 22H2. FormaMill has not been tested on Windows 10 hardware. |

[FreeCAD 1.1.4](https://www.freecad.org/downloads) supports Windows 10. [Qt 6.8](https://doc.qt.io/qt-6.8/windows.html) requires 1809 or newer. Check with IT for older systems.

## Install and open your first project

1. [Download Install-FormaMill.cmd](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/Install-FormaMill.cmd) or use the [release page](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview1). Check the publisher is **iamsikun/formamill-desktop**. The green Code button downloads development source. Use the installer above for normal use.
2. Double-click the downloaded file as a regular user. Allow 6 GB of free space. Setup downloads about 551 MB from this release and FreeCAD’s official GitHub release, verifies both archives and extracts them. Step `[3/3]` can take several minutes. The script is unsigned. If blocked, ask IT to review the [script](Install-FormaMill.cmd) and [checksums](SHA256SUMS.txt). Keep system protections enabled.
3. On the home screen, click **Sample project** (SYN_BOX). Rotate the cabinet, save a copy in Documents, close it and reopen it. Keep original drawings separate.

Use the desktop or Start menu shortcut next time. If missing, press **Win + R**, paste the following path and open `Launch-FormaMill.cmd`. The illustrated bilingual manual is in `FormaMill User Manual/index.html` in the same folder.

```text
%LOCALAPPDATA%\FormaMillApps\v0.1.0-preview1
```

## Ask ChatGPT or another assistant for help

Copy this prompt. If the assistant cannot open the link, paste this page too.

> Read https://github.com/iamsikun/formamill-desktop/blob/main/README.en.md and guide me through FormaMill setup. Check my Windows version and system type first. Give me one step at a time and wait for my reply. Skip AI setup for now. Help me open, save and reopen the sample. If you cannot operate my computer, tell me where to click. Use the actual error message to troubleshoot.

**For assistants** — Follow the system table. Explain the Windows 10 test limitation and continue with a trial on eligible PCs. Stop on unsupported systems. If authorized to operate locally, explain download sources, per-user location and shortcuts, obtain consent and verify the script’s SHA-256 before running it. Otherwise guide the user. Never request keys, upload drawings, change security policies or open ports. Confirm that the sample opens before reporting success.

## Offline installation for a workshop

On a connected PC, download the setup script above, the [FormaMill ZIP](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/FormaMill-Windows-x64.zip) and [FreeCAD portable archive](https://github.com/FreeCAD/FreeCAD/releases/download/1.1.4/FreeCAD_1.1.4-Windows-x86_64-py311.7z). **Keep all three files together under their original names. Leave both archives compressed.** Copy the folder to the target PC and double-click the script. Install once per Windows user. IT can use `--no-launch` to skip startup.

## Troubleshooting and maintenance

- **Download failed** — Check access to GitHub Releases or use offline setup. On SHA256 mismatch, stop and download fresh copies from the official links. Check for duplicate filename suffixes like (1).
- **Extraction failed** — Check disk space and Windows updates. If Windows 10 reports a missing `tar.exe` or unsupported `.7z`, ask IT to check the system extractor. Offline setup uses it too. After closing setup, remove only the failed run’s `setup-…` folder shown in the error under `%LOCALAPPDATA%\FormaMillApps`.
- **Already installed** — Open the version folder above. To reinstall, back up projects, quit FormaMill and rename the existing version folder first.
- **Update or uninstall** — Save work outside the app folder. Open your files in the new version before removing the old folder. To uninstall, quit, remove the version folder and its shortcuts. Preferences and assistant history remain in `%LOCALAPPDATA%\FormaMill`. Cloud credentials are stored separately in Windows Credential Manager.
- **Get help** — Share the Windows version, failing step and redacted error text. Keep customer data, projects, keys and pairing files out of public issues.

<a id="llm"></a>

## Connect a language model (LLM)

Installation guidance needs no pairing. For project-aware assistance, open **Sample project** and choose one route. Setup connects no model automatically.

| Goal | Route | You need |
| --- | --- | --- |
| Work offline on the shop PC | A · Local model | A running local server and downloaded model |
| Use a cloud model inside FormaMill | B · Cloud API | Shop approval, API key and model ID |
| Ask an external assistant about the open project | C · Client pairing | A local MCP-capable client on the same PC |

### A · Local model with Ollama

1. Install [Ollama](https://ollama.com/download/windows) separately, download a local chat model capable of JSON output and start the service. Run [`ollama list`](https://docs.ollama.com/cli) in PowerShell and copy the complete NAME, including its tag. No model weights are bundled.
2. Open **Settings → Assistant and connections… → Model settings…**. Choose `ollama` as **Provider**, keep the default endpoint and enter the name as **Model ID**. For default local Ollama leave the API key blank and private network access off.
3. Start with `json` as **Planning mode**. Click **Test and list models**. Look for `pass` under `checks → json → status`, confirm the model ID and save. If the image check fails, try text only. Use `tools` for reliable tool calling or `text` for text-only models that can still return JSON.
4. If using a different runtime, load the model and start its API server. Choose the matching provider below and adjust the port if needed.

| Provider | Default local endpoint |
| --- | --- |
| `ollama` | `http://127.0.0.1:11434/v1/chat/completions` |
| `lmstudio` | `http://127.0.0.1:1234/v1/chat/completions` |
| `llamacpp` | `http://127.0.0.1:8080/v1/chat/completions` |

### B · Cloud API with OpenAI

1. Obtain approval first. Real requests may send conversation, project context and attached images. Diagnostics use synthetic data and can incur charges. [ChatGPT and API billing are separate](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).
2. Get a project key from the [OpenAI API platform](https://platform.openai.com/api-keys) and a model ID your project can use. Enter the key only in the **API key** field. Keep it out of chats, screenshots and GitHub.
3. Open **Settings → Assistant and connections… → Model settings…**. Choose `openai`, keep the default endpoint and enter the model ID and key. Alternatively choose `anthropic`, `google`, `deepseek` or `kimi` with that provider’s credentials. Update the model ID when switching providers.
4. Select `json`, click **Test and list models**, choose a working mode and save. Windows Credential Manager stores the key. Leaving it blank later reuses the stored key. To delete it choose **Remove stored API key**.

**Verify A or B** — First confirm the relevant diagnostic passed (for `text`, check `stream` for a text response). Built-in rules can handle simple edits, so a preview alone does not prove the model is connected. Select the sample cabinet, press **Ctrl + K**, type “Make the selected cabinet 50 mm wider. Preview only” and choose **Ask the assistant to propose this change**. Expect a preview from 600 to 650 mm. Discard the proposal after checking. If only command search appears, check that settings were saved and the status bar no longer shows “Assistant · off”.

### C · Connect an external assistant using MCP

1. Open the sample and choose **Settings → Assistant and connections… → Connect an AI client…**. Select a private local folder and explicitly choose **Read only** for the first trial. Keep the project open.
2. Open the generated `FormaMill-connect-…` folder. In a local STDIO client, add a server using the exact `command`, individual `args` and optional `env` from `codex-mcp.toml`. For [Codex](https://developers.openai.com/codex/mcp/), merge its complete `[mcp_servers.formamill]` entry and related settings into `%USERPROFILE%\.codex\config.toml`. Preserve other entries and avoid duplicate sections. Claude Code can use the generated `claude-code.json`.
3. Reload the client, check that FormaMill tools appear and ask “Read the open FormaMill project and report the cabinet width without changing anything.” Expect **600 mm**. Read-only access can still send data to the client’s provider. Check authorization first.
4. To edit, pair again with **Read and propose changes**. Review and approve inside FormaMill, then ask the client to submit the approved change. Closing the project or choosing **Disconnect clients** invalidates the pairing. Replace the old entry when pairing again.

Ordinary web chat cannot open a local pairing file. If your client lacks local MCP support, use A or B. Remote access requires administrator setup for HTTPS and OAuth as covered in `root/docs/agent-remote.md` in the installation. Keep pairing files private and ports closed. See `root/docs/agent-clients.md` for more clients.

**Connection problems** — For refused connections check the service and port. For unknown models verify the full ID. For 401/403 check key and permissions. For 429 check quotas and rate limits. A model list alone does not verify a proposal. Try the sample.

## Development and testing

This repository maintains source, tests, documentation and Windows releases together. Develop on main and install from [Releases](https://github.com/iamsikun/formamill-desktop/releases). With Python 3.11–3.13, Git and uv, run `uv run --frozen --extra mcp python -m pytest -q` at the repository root. Some tests require a specific platform or private sample. Keep orders, customer drawings, keys and audit materials out of Git.

The application ZIP includes FormaMill Python source, the MIT license and third-party notices in `root/THIRD_PARTY_NOTICES.md`. FreeCAD 1.1.4 comes directly from its [upstream release](https://github.com/FreeCAD/FreeCAD/releases/tag/1.1.4).
