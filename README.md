# FormaMill 家具设计桌面版

简体中文 · [English](README.en.md) · [下载 Windows 安装程序](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/Install-FormaMill.cmd) · [连接 LLM](#llm)

画柜体、改板件尺寸、看效果图、导出参考清单。**Windows x64 · v0.1.0-preview1**。基础功能可离线使用，无需 GitHub 账号、编程工具或 AI 密钥。仅供设计和复核，不能直接下发机床。

## 安装前先看电脑版本

按 **Win + R**，输入 `winver` 看版本号。再打开 **设置 → 系统 → 关于（系统信息）**，查看“系统类型”。需要 **64 位操作系统、基于 x64 的处理器**。本包不适用 32 位系统、ARM 或 Mac。

| 系统 | 建议 |
| --- | --- |
| Windows 11 x64 | 已验证下载安装、打开示例、保存和重新打开 |
| Windows 10 x64，1809 或更高 | 可试装，建议先在一台 22H2 电脑验证。FormaMill 尚未在 Windows 10 实机测试 |

[FreeCAD 1.1.4](https://www.freecad.org/downloads) 支持 Windows 10，[Qt 6.8](https://doc.qt.io/qt-6.8/windows.html) 要求 1809 或更新版本。更早系统请先联系管理员。

## 第一次安装

1. [点击下载 Install-FormaMill.cmd](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/Install-FormaMill.cmd)（[备用下载页](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview1)）。请认准发布者 **iamsikun/formamill-desktop**。绿色 Code 按钮下载的是开发源码。普通用户只需上面的安装程序。
2. 双击下载的文件。普通用户即可，建议留出 6 GB 空间。安装程序从本项目和 FreeCAD 官方 GitHub 下载约 551 MB，校验后解压。看到 `[3/3]` 请耐心等几分钟。脚本未签名，若系统或公司策略拦截，请交给管理员核对[脚本](Install-FormaMill.cmd)和[校验值](SHA256SUMS.txt)，不要关闭防护。
3. 等 FormaMill 首页打开，点击首页的 **示例工程**（SYN_BOX），能看到柜体并旋转视图就完成了。试试另存到“文档”，关闭再打开。请先用示例练习，保留原始图纸。

下次用桌面或开始菜单的 FormaMill 快捷方式。如果没有快捷方式，按 **Win + R**，粘贴下面这行并回车，双击 `Launch-FormaMill.cmd`。中文图文手册在同一目录的 `FormaMill User Manual/index.html`。

```text
%LOCALAPPDATA%\FormaMillApps\v0.1.0-preview1
```

## 让 ChatGPT 或其他助手带你安装

复制这段话给助手。如果它打不开网页，把本页文字也粘贴过去。

> 请读 https://github.com/iamsikun/formamill-desktop 的 README，用中文一步一步带我安装 FormaMill。先教我确认电脑型号和系统类型，每次只说一步，等我回复。先不接 AI，陪我打开示例、保存并重新打开。遇到报错请按原文排查。如果你不能操作我的电脑，告诉我该点哪里。

**给助手**　先按上表确认系统和架构。Windows 10 符合条件时说明尚未实测，继续指导试装。表外系统请停下，不要假设有对应安装包。具备本地操作权限时，先说明下载来源、用户目录和快捷方式变化，经同意后校验安装脚本 SHA-256 再运行。仅能浏览网页时请逐步指导。不要代填密钥、上传图纸、改安全策略或开放网络端口。未确认示例打开前不要声称安装成功。

## 工厂离线安装

联网电脑下载上面的安装脚本、[FormaMill 程序包](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1/FormaMill-Windows-x64.zip) 和 [FreeCAD 官方便携包](https://github.com/FreeCAD/FreeCAD/releases/download/1.1.4/FreeCAD_1.1.4-Windows-x86_64-py311.7z)。**三个文件原名放在同一个文件夹，不要解压**。拷到目标电脑，双击安装脚本。每个 Windows 用户各装一次。管理员可加 `--no-launch` 只安装。

## 常见问题

- **下载失败**　检查能否访问 GitHub Releases。网络受限时用上面的离线方案。出现 SHA256 mismatch 请停止，重新从对应官方链接下载，检查是否被浏览器加了 (1)。
- **解压失败**　检查磁盘空间和 Windows 更新。Windows 10 若提示找不到 `tar.exe` 或不支持 `.7z`，离线安装也会用到它，请交给管理员检查系统解压工具。失败的临时文件在 `%LOCALAPPDATA%\FormaMillApps` 中，关闭安装程序后只清理本次报错显示的 `setup-…` 目录。
- **已经安装**　同版不会覆盖。按上面的路径启动。需要重装时先备份工程，退出软件，把旧版本目录改名再安装。
- **更新或卸载**　工程放在程序目录之外。新版装到独立目录，确认工程能打开再删除旧版。卸载时退出程序并移除对应版本目录及快捷方式。偏好和助手记录保留在 `%LOCALAPPDATA%\FormaMill`，云服务凭据另在 Windows 凭据管理器中。
- **需要帮助**　只提供系统版本、出错步骤和脱敏后的报错文字。公开 Issue 中不要放客户信息、工程、密钥或配对文件。

<a id="llm"></a>

## 如何连接大语言模型（LLM）

只需要 ChatGPT 教你安装，发上面的提示词即可。要让 AI 看懂当前柜体，请打开**示例工程**，再按用途选下面一种方式。安装不会自动连接任何模型。

| 想做什么 | 选哪一种 | 需要准备 |
| --- | --- | --- |
| 在厂内电脑离线提问 | A 本地模型 | 本机模型服务和已下载的模型 |
| 在 FormaMill 里调用云端模型 | B 云 API | 厂方授权、提供方 API 密钥和模型 ID |
| 在外部助手里询问当前工程 | C 客户端配对 | 同机支持本地 MCP 的客户端 |

### A · 本地模型，以 Ollama 为例

1. 在这台电脑上单独安装 [Ollama](https://ollama.com/download/windows)，下载一个能输出 JSON 的本地对话模型并启动服务。在 PowerShell 输入 [`ollama list`](https://docs.ollama.com/cli)，记下 NAME 列的完整名称（包括冒号后的标签）。安装包不含模型。
2. 在 FormaMill 打开 **设置 → 助手与连接… → 模型设置…**。提供方选 `ollama`，保留自动填入的端点。把上一步的名称填入 **模型 ID**。默认本机 Ollama 的 API 密钥留空，不用勾选私有网络。
3. 规划模式先选 `json`，点 **测试并列出模型**。检查返回结果中 `checks` 的 `json` 是否为 `pass`，核对模型 ID 后保存。图片测试失败时，仍可试纯文字。支持工具调用可选 `tools`，只支持文本可试 `text`（仍需能返回 JSON）。
4. 已有其他服务时，在下表选对应提供方，加载模型并启动其 API 服务。端口如有修改，请按实际值填写。

| 提供方 | 默认本机端点 |
| --- | --- |
| `ollama` | `http://127.0.0.1:11434/v1/chat/completions` |
| `lmstudio` | `http://127.0.0.1:1234/v1/chat/completions` |
| `llamacpp` | `http://127.0.0.1:8080/v1/chat/completions` |

### B · 云端 API，以 OpenAI 为例

1. 先取得工厂许可。真实请求可能发送对话、工程上下文和附图。诊断使用合成数据，也可能产生费用。[ChatGPT 订阅与 API 分开计费](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)。
2. 从 [OpenAI API 平台](https://platform.openai.com/api-keys) 获取项目密钥和有权限使用的模型 ID。只在软件的 **API 密钥** 栏输入密钥，不发到聊天、截图或 GitHub。
3. 进入 **设置 → 助手与连接… → 模型设置…**，提供方选 `openai`，保留默认地址，填入模型 ID 和密钥。也可选 `anthropic`、`google`、`deepseek` 或 `kimi`，使用对应平台的密钥和模型 ID。切换提供方后记得更新模型 ID。
4. 选择 `json`，点 **测试并列出模型**，按结果选择可用模式并保存。密钥存入 Windows 凭据管理器。以后留空会复用密钥，要删除请点 **移除已存储的 API 密钥**。

**验证 A 或 B**　先在测试结果中确认所选模式的检查通过（`text` 可查看 `stream` 测试）。部分简单指令可由内置规则处理，单看预览不能证明模型已连接。选中示例柜，按 **Ctrl + K**，输入“把选中的柜子加宽 50 毫米，只显示提议”，选择 **请助手提出这项修改**。检查宽度是否从 600 变为 650 毫米。先看预览，练习时可直接放弃提议。若只看到命令搜索，检查设置是否保存、状态栏是否仍显示“助手 · 未启用”。

### C · 连接外部助手（MCP）

1. 打开示例工程，进入 **设置 → 助手与连接… → 连接 AI 客户端…**。选择本机私有目录，首次请主动选 **只读**。保持工程打开。
2. 打开生成的 `FormaMill-connect-…` 文件夹。在支持本地 STDIO 的客户端中添加服务器，照抄 `codex-mcp.toml` 中的 `command`、每个 `args` 参数和可选的 `env`。用 [Codex](https://developers.openai.com/codex/mcp/) 时，可把完整的 `[mcp_servers.formamill]` 及相关配置合并到 `%USERPROFILE%\.codex\config.toml`，保留已有配置，避免重复添加同名项。Claude Code 可使用生成的 `claude-code.json`。
3. 重新加载客户端，确认工具列表出现 FormaMill，再问“请读取 FormaMill 当前工程，告诉我柜体宽度，不做修改”。应能读到 **600 毫米**。只读仍可能把工程信息交给外部服务，先确认数据许可。
4. 要编辑请重新配对，选 **读取并提议修改**，在 FormaMill 审核批准后让客户端继续提交。关闭工程或选择 **断开客户端** 后，旧配对失效。下次用新配置替换旧条目。

普通网页聊天无法直接读取本机配对文件。若客户端没有本地 MCP 入口，请用 A 或 B。远程接入由管理员按安装目录的 `root/docs/agent-remote.md` 配置 HTTPS 和 OAuth。不要公开配对文件或端口。更多操作见[设计助手指南](AI.md)和安装目录中的 `root/docs/agent-clients.md`。

**连不上时**　连接被拒绝先查服务和端口。模型不存在就核对完整 ID。401/403 请检查密钥及权限，429 请检查额度或限速。只有模型列表并不能证明模型能完成提议，请用示例验证。

## 开发与测试

本仓库统一维护源码、测试、文档和 Windows 发布包。日常开发使用 main 分支，安装请选 [Releases](https://github.com/iamsikun/formamill-desktop/releases)。源码测试需要 Python 3.11–3.13、Git 和 uv。在仓库根目录运行 `uv run --frozen --extra mcp python -m pytest -q`。部分测试按平台或私有样本可用性跳过。请勿提交实际订单、客户图纸、密钥或审计资料。

程序包内含 FormaMill 的 Python 源码、MIT 许可和第三方声明（`root/THIRD_PARTY_NOTICES.md`）。FreeCAD 1.1.4 由用户从[上游发布页](https://github.com/FreeCAD/FreeCAD/releases/tag/1.1.4)直接获取。
