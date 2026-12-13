# Connect an external assistant to FormaMill

Open your project in FormaMill. In Design Assistant, choose **Connect assistant**, select a destination for its install files, and choose the scope. Create a separate pairing for each client. The generated client configuration points to a private descriptor in your user profile. Keep that descriptor on this computer. Closing the paired project, disconnecting, or restarting the bridge ends the pairing. Use the newly generated settings when pairing again.

The client can see only projects paired with its session. A write may return an approval requirement. Inspect the proposal in FormaMill, approve it there, and ask the client to submit the same proposal. After an uncertain result, use `operation_status` before retrying. Reuse the same idempotency key when checking or retrying that request.

## Generate local install files

Use the client export in the Design Assistant or run the following from a development checkout. Choose a new output directory. It contains separate configuration and install files for each client.

```sh
python -m formamill.agent_connectors \
  --command '/absolute/path/to/.venv/bin/python' \
  --script '/absolute/path/to/formamill/tools/start_agent_mcp.py' \
  --pairing '/absolute/private/path/to/配对.json' \
  --output '/absolute/path/to/FormaMill clients'
```

For the installed macOS bundle, set `--command` to the absolute `FormaMill.app/Contents/Resources/mcp` path and omit `--script`. The desktop export includes the engine path from the running app. When generating from the command line, use `--freecad-app` if FreeCAD is installed outside `/Applications/FreeCAD.app`. On Windows, use the full path to the FreeCAD `bin\python.exe` and set `--script` to the installed `root\tools\start_agent_mcp.py`. Arguments remain separate even if paths contain spaces or Chinese characters.

### ChatGPT desktop with a local Codex host, Codex CLI and Codex IDE

In ChatGPT desktop, open **Settings → MCP servers → Add server**. Choose **STDIO** and copy the `command`, each `args` entry, and the optional `env` from `codex-mcp.toml`. Save, restart the host when prompted, and use `/mcp` to confirm discovery. Use the local host for projects on the same machine. For Codex CLI or the IDE extension, use the generated `codex-mcp.toml` table in the chosen host's MCP configuration. The generated `codex` directory can also be registered with `codex plugin marketplace add <absolute/path/to/generated/codex>` if your workspace permits local plugins. It includes the editing skill and a bundled server entry. Use either the plugin or the standalone MCP entry in a given host. The ChatGPT desktop app, Codex CLI and the IDE share MCP configuration on the same host. OpenAI's ChatGPT session authentication applies to trusted first-party MCP servers. FormaMill uses its own pairing, and its optional OpenAI provider uses Platform API credentials. [OpenAI desktop and Codex MCP setup](https://learn.chatgpt.com/docs/extend/mcp) · [OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins)

### Claude Code, Claude Desktop and Cowork

For Claude Code, add the generated `claude-code.json` `mcpServers` entry to your approved project or user MCP configuration, or start a test with `claude --mcp-config <path/to/claude-code.json>`. Use `/mcp` to inspect the server. The `claude-code/formamill` folder is a plugin for Claude Code or desktop Cowork. Claude Code accepts it with `claude --plugin-dir <path/to/claude-code/formamill>`. In Cowork use the local plugin installation flow your workspace permits. The directory contains its own server entry, so install either the plugin or the standalone entry in a given client. [Claude Code MCP setup](https://code.claude.com/docs/en/mcp) · [Claude Code plugin reference](https://code.claude.com/docs/en/plugins-reference) · [Claude desktop and web connector compatibility](https://support.claude.com/en/articles/11725091-when-to-use-desktop-and-web-connectors)

For Claude Desktop chat, open **Settings → Desktop app → Manage Extensions → Advanced settings → Install Extension**, then choose `formamill.mcpb`. In the extension settings, choose the generated `claude-launch.json`. The extension uses Claude Desktop's bundled Node runtime to start the FormaMill worker by absolute path and uses the descriptor chosen in FormaMill. A Team or Enterprise admin can disable custom local extensions or allow only an approved set. [Claude Desktop Extensions](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) · [MCPB 0.3 manifest](https://github.com/modelcontextprotocol/mcpb/blob/main/MANIFEST.md)

### Gemini CLI

Install the generated extension with `gemini extensions install <path/to/gemini/formamill>` or add the command separately with `gemini mcp add formamill <command> -- <args...>`. Open Gemini CLI in a trusted directory and check `/mcp`. Leave its normal tool confirmation settings enabled. The Gemini CLI connection uses the local app on this machine. Gemini web uses the Connected Apps setup below. [Gemini CLI MCP setup](https://geminicli.com/docs/tools/mcp-server/) · [Gemini CLI extension format](https://geminicli.com/docs/extensions/reference/)

## Try a design request

Select a cabinet in FormaMill, then send the following to your connected assistant.

> 在 FormaMill 里，把我选中的这个柜子加宽 5 厘米。只改这一个柜子。请先告诉我原宽度和改后的宽度，展示预览，等我在 FormaMill 确认。

Check the width, linked instances and issues in the Design Assistant. Approve the proposal there. Ask the assistant to apply that proposal and read back the live project. To restore the previous design, ask it to undo the same edit and confirm in FormaMill. If someone edited the project in between, review what native Undo would change before approving it.

Clients that support MCP Apps can display an interactive preview card with board outlines, field changes and issue differences. Its Apply and Undo buttons use the same MCP tools as chat and still require approval in the Design Assistant. Tool results provide structured and readable output in clients without cards. For a finished export, use `read_artifact` with the ID returned by its operation. Clients supporting MCP resources can also read `formamill://artifact/{artifact}/{offset}`. [MCP Apps support](https://developers.openai.com/plugins/build/chatgpt-ui)

## Loopback Streamable HTTP

A native MCP client that cannot start a stdio subprocess can use the sidecar with `--transport streamable-http --port 8771` and the same pairing argument. Set a separate random `FORMAMILL_MCP_HTTP_TOKEN` of at least 32 ASCII characters in the sidecar environment. Point the client to `http://127.0.0.1:8771/mcp` and send it as `Authorization: Bearer …`. Use a client's secret store or token environment reference where supported. The listener binds only `127.0.0.1`, validates the `Host` header and rejects requests with `Origin`. For example, Codex supports `--bearer-token-env-var FORMAMILL_MCP_HTTP_TOKEN` when adding the URL. The local listener belongs on the user's computer. A remote client needs the deployment below.

## Browser and Work Cloud compatibility

The remote gateway and pairing steps are described separately. The browser clients connect to an authorized remote MCP URL. A local stdio plugin in a desktop workspace does not grant a cloud executor access to your computer. [Remote gateway deployment](agent-remote.md)

| Client | Requirements from official documentation, checked November 11, 2026 | Live web verification |
| --- | --- | --- |
| ChatGPT web and Work Cloud | Add a custom MCP server in ChatGPT Plugins. Workspace and Lockdown settings apply. Streamable HTTP and OAuth are supported. A private test can use Secure MCP Tunnel with a Platform runtime API key, tunnel association, `Tunnels Read + Use` and the workspace's custom MCP permission. A public submission needs a stable public HTTPS endpoint. Check custom plugin visibility on the target account and supported region. The documentation does not specify an English-only restriction. [Custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server) · [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) | Pending an eligible workspace, authorized gateway and sign-in. |
| Claude web and Cowork remote connectors | The server must be reachable from Anthropic's network. Team Owners and Primary Owners can add a custom connector. In Enterprise, the documented delegated role can also add one. Each user connects their own account. The documentation supports OAuth with Claude identity, automatic registration or a provided client, and fixed request credentials. Check target plan and country. The documentation does not specify an English-only restriction. [Claude remote connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | Pending a connected account and authorized gateway. |
| Gemini web custom Connected Apps | Official Google documentation confirms custom MCP apps. They require a personal Google account, age 18 or older, a US location, English, and Keep Activity enabled. Work or school accounts are currently ineligible. Add the HTTPS MCP URL through Connected Apps settings. The UI permits advanced OAuth setup for servers without Dynamic Client Registration. Google documents confirmation for writes. [Gemini custom Connected Apps](https://support.google.com/gemini/answer/17209137?hl=en) · [Connected Apps Platform](https://developers.google.com/connected-apps/mcp) | Pending an eligible account and authorized gateway. |

## Verification and diagnostics

The sidecar uses official MCP Python SDK 2.3.0. The contract tests exercise tool discovery, structured and text output, a real stdio subprocess, real Streamable HTTP on loopback, invalid Origin/Host rejection and session revocation. Run `uv run --extra mcp python -m pytest tests/test_agent_mcp.py -q` in the development checkout. Check the installed client separately by discovering tools, reading the paired project, previewing a synthetic change, approving and applying it, reading back the result, and undoing it. Record the model, client version, transport and project receipts. [SDK release](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0)

The generated Claude plugin passed strict manifest validation in Claude Code 2.1.305. The Claude Desktop bundle manifest passed the official MCPB 2.1.2 validator. The generated Gemini extension passed Gemini CLI 0.29.7's bundled validation handler. Its normal CLI startup required an authenticated account. In the exact final macOS ARM archive, Claude Code connected to the packaged MCP worker and discovered seven scoped fixture tools. The Claude API rejected the conversation because its OAuth session expired and could not be refreshed. The live project stayed at 600 mm, and native geometry still matched the revision. See `artifacts/release/design-assistant/evidence/claude-code.json`. After signing in to Claude Code again, repeat the fixture below with `python -m tools.evaluate_claude_agent` and `--model sonnet`. Live Claude and Gemini model conversations, ChatGPT desktop plugin UI rendering, and web connections remain unverified.

On November 11, 2026, Codex CLI 0.153.4 with `gpt-6-astra` used its ChatGPT login and a separate FormaMill pairing over stdio. The macOS ARM package and FreeCAD 1.1.4 presented a synthetic `SYN_BOX` project. The real chat discovered the server, previewed a 5 cm increase on cabinet `box`, applied it, and read back 650 mm. The first Undo request waited for approval. After the fixture's trusted Dock approval, the next chat applied the exact request and read back 600 mm. The geometry checks matched the original revision and the native edit sequence advanced. Evidence is in `artifacts/release/design-assistant/evidence/codex-cli.json` and `codex-native-gui.json`. This verifies the local Codex CLI connection using the packaged worker. The packaged preview card was subsequently verified at the SDK resource layer.

For reproduction, launch the packaged FormaMill application with `tools/agent_gui.FCMacro`, a new `FORMAMILL_AGENT_EVIDENCE` directory and `FORMAMILL_AGENT_WAIT_FOR_CODEX=1`. The fixture writes `ready.json` and a private `pairing.json`. From the checkout, run `python -m tools.evaluate_codex_agent` with `--project SYN_BOX --instance box --width-um 600000`, the pairing path, `--command` pointing at the packaged MCP launcher, `--model gpt-6-astra`, and a new `--evidence` directory. Add `--named-target` to repeat the named cabinet case and `--freecad-app` for a nonstandard engine location. The script uses a temporary Codex configuration with only the listed fixture tools and leaves user MCP settings untouched. Once `result.json` reports `pass`, create `finish` in `FORMAMILL_AGENT_EVIDENCE` so the GUI macro performs the final geometry check and closes. If the chat stops after the Undo approval, `--resume-undo` uses the same applied receipt without repeating the edit.

If a client shows no tools, check that it launched the installed worker and that your workspace allows custom MCP servers. If discovery succeeds and a tool reports `NOT_CONNECTED` or `NOT_PAIRED`, reopen the project and generate or renew its pairing. If the proposal is stale, read the project again and create a new preview. Check the client MCP status and the Design Assistant before changing any system configuration.
