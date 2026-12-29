# FormaMill 家具设计

简体中文 · [English](README.en.md) · [下载页](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6) · [遇到问题](#help) · [连接设计助手](#llm)

用 FormaMill 画柜子、改尺寸、看效果图、导出参考清单。第一次可以从一个 **600 毫米** 宽的示例柜开始。软件自带 FreeCAD，下载后可以离线练习，无需注册、编程或设置 AI。

**便携试用版 · Windows v0.1.0-preview6 · Mac v0.1.0-preview6**　仅供设计和复核，请勿将导出文件直接用于机床。

**[C 盘空间少或已拿到移动硬盘](#usb)** · [选择下载](#choose) · [已经打开软件，试做一个柜子](#sample)

## 让 ChatGPT 一步一步带你用

把下面整段复制给 ChatGPT。已经打开软件了？直接说你现在看到什么，它就可以从这一步接着教。

```text
https://github.com/iamsikun/formamill-desktop
请读这个项目的中文 README，用中文教我用 FormaMill。
先问我现在做到哪一步了。每次只告诉我一个操作、点哪里、应该看到什么，等我回复再继续。
下载前请带我看系统版本和剩余空间。C 盘空间少就优先用其他盘或移动硬盘。
先不用配置 AI。请陪我把示例柜改成 650 毫米宽，保存后再打开确认。
```

如果 ChatGPT 打不开链接，把本页从“选哪个版本”到“保存后再打开”的文字发给它。

<a id="choose"></a>

## 选哪个版本

| 你的电脑 | 只需下载一个文件 | 接下来 |
| --- | --- | --- |
| Windows 10 或 11，C 盘空间少 | [下载 Windows 便携版 ZIP · 约 266 MiB](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-Windows-x64-portable.zip) | [用 D 盘或移动硬盘](#usb) |
| Windows 10 或 11，本机空间充足 | [下载同一个 Windows ZIP](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-Windows-x64-portable.zip) | [在本机打开](#windows) |
| Mac，配备 Apple 芯片 | [下载 Mac 版 DMG · 约 216 MiB](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/FormaMill-0.1.0-macOS-arm64-portable.dmg) | [在 Mac 上打开](#mac) |

**Windows**　按 **Windows 键 + I**，点 **系统 → 关于（系统信息）**。看“系统类型”，需要 **64 位操作系统、基于 x64 的处理器**。Windows 10 还要看“Windows 规格”里的“版本”，至少 **1809**，22H2 也可以试。按 **Windows 键 + E**，点 **此电脑**，每个盘下面会显示可用空间。

**Mac**　需要 macOS 14 或更新版本。点左上角 ** → 关于本机**，看“芯片”是否写着 Apple M 系列。此版本不适用于 Intel Mac、32 位 Windows 或 Windows ARM。

Mac 版已在 Apple 芯片 Mac mini 上实测。Windows 版已在一台 Windows 11 电脑上通过自动测试，包括修改、保存、导出和渲染，**尚未在 Windows 10 或老电脑上运行过**。请先试示例。下载请认准 `iamsikun/formamill-desktop`。绿色 **Code** 按钮和 **Source code** 提供开发源码。遇到系统安全拦截，请[先停下来核对](#help)。

<a id="usb"></a>

## C 盘空间少，用其他盘或移动硬盘

**已经有人帮你准备好移动硬盘了？** 插上它，找到 `FM` 文件夹，直接从第 3 步开始。盘符可能会变，下面用 `E:` 举例。

1. **准备空间。** 建议选至少有 **2 GB 可用空间** 的 NTFS 盘，工程另留空间。普通 U 盘可能需要更多空间，请勿格式化。可以在另一台 Windows 电脑上下载和解压，再把移动硬盘带到旧电脑。只有一台电脑时，下载时选 **另存为**，直接存到空间充足的盘。
2. **解压整个文件。** 右键点下载的 `FormaMill-0.1.0-Windows-x64-portable.zip` → **全部解压缩…**，目标填 `E:\FM`，把 `E:` 换成实际盘符。等解压结束。如果在另一台电脑上准备，安全弹出后再接到旧电脑。
3. **打开软件。** 打开解压好的 `FM` 文件夹，双击 **`Launch-Low-Space.cmd`**。有的电脑只显示 **Launch-Low-Space**。第一次打开时，黑色窗口会显示 **Compressing the app folder to save space**，意思是正在压缩程序文件夹来节省空间。可能要等几分钟，请不要关闭窗口，完成后软件会自动打开。等到出现 **示例工程**，就可以[开始练习](#sample)了。
4. **下次仍用这个文件打开。** 这个方式不会创建桌面快捷方式。先保存并退出软件，再安全弹出移动硬盘。

确认能重新打开练习文件后，可删除下载的 ZIP，保留解压好的整个文件夹。

在这个例子中，临时文件和导出的成果分别放在 `E:\FormaMill-Data\Temp` 和 `E:\FormaMill-Data\Outputs`。软件一次只处理一个导出或渲染任务。设置、最近打开的路径和助手记录仍在这台电脑上，Windows 自身也需要一些可用空间。

<a id="windows"></a>

## 在 Windows 本机打开

先留出 **2 GB** 空间。右键点 Windows ZIP → **全部解压缩…**，选一个可写的空文件夹，例如 `D:\FM`。解压完成后进入文件夹，双击 **`Launch-FormaMill.cmd`**。首次启动会尝试添加桌面和开始菜单快捷方式。以后也可以双击原文件启动。[去打开示例工程](#sample)

解压后的软件约占 630 MB。如果想在 NTFS 盘上减到约 280 MB，请改用 **`Launch-Low-Space.cmd`** 打开，做法见[上面的第 3 步](#usb)。确认能重新打开练习文件后，可以删除 ZIP。

<a id="mac"></a>

## 在 Mac 上打开

建议留出 **2 GB** 空间，安装后约占 690 MB。打开下载的 **`FormaMill-0.1.0-macOS-arm64-portable.dmg`**，将 **FormaMill** 拖到 **Applications（应用程序）**。复制结束后推出磁盘映像，从“应用程序”打开 **FormaMill**，然后[试做示例柜](#sample)。此试用版未经过 Apple 公证。如果 macOS 拦截，请保留系统防护并[查看帮助](#help)。

<a id="sample"></a>

## 打开示例柜，保存后再打开

1. 如有首次设置，选 **简体中文** 和 **mm**，导航保持默认，点 **开始使用**。
2. 在首页 **左下角** 点 **示例工程**。你会看到一个带层板的柜子。
3. **单击一次**柜子。在右侧 **尺寸 → 宽** 里，把 `600` 改成 `650`，按 **回车**。双击会进入板件编辑。
4. 按 **Ctrl + S**（Mac 用 **⌘ + S**）。选程序文件夹以外的位置，例如 `E:\我的图纸` 或“文稿”，保存为 `练习.fmill`。等顶部显示 **已保存** 再退出。
5. 再次启动，点 **打开文件…**，选刚才的 `练习.fmill`。单击柜子，看到宽度仍是 **650 毫米** 就成功了。再点“示例工程”会新建一个 600 毫米的柜子。

<details>
<summary>看图找按钮 · 右边是“开始使用”，左下角是“示例工程”</summary>

![FormaMill 中文首页，右侧有开始使用，左下角有示例工程](docs/manual/img/welcome.zh.png)

</details>

**布置房间**　保存后，在左侧柜体库往下滚到 **软装** 或 **电器**，点一下沙发、盆栽或冰箱即可放置。选中柜体，在右侧打开 **饰面、拉手与柜脚**，就能选拉手。点图纸上方的 **实景** 查看材质和阴影。这些都不会改动板件和拆单，点“撤销”即可还原。

**想看效果图？** 保存后点顶部的 **渲染**。下面是用这个 650 毫米示例柜生成的效果图。老电脑可以跳过这一步。

![带一层隔板的 650 毫米示例柜效果图](docs/manual/img/practice-650.jpg)

**想让客户走进去看？** 在渲染窗口点 **互动与风格 → 客户漫游…**，会得到一个 HTML 文件，用浏览器打开就能在房间里走动、换灯光和饰面。客户的选择可以发回来，由你决定是否采用。只有 SketchUp 文件时，点开始页的 **拍摄 SketchUp 文件…**，也能拍照片和做漫游。需要有可用显卡，老电脑只能得到照片。iPhone 的打开方法和发送前的检查见[渲染说明](docs/rendering.md#客户漫游)。

<a id="help"></a>

## 遇到问题

| 看到的情况 | 先做这一步 |
| --- | --- |
| 下载很慢、找不到文件 | 打开 [Windows 版](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6)或 [Mac 版](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6)的发布页，展开 **Assets**。Windows 选文件名结尾是 `Windows-x64-portable.zip` 的文件，Mac 选 `macOS-arm64-portable.dmg`。 |
| 只有 `Install-FormaMill.cmd` 或 `FormaMill-Windows-x64.zip` | 这是旧版的文件。旧安装程序从移动硬盘运行也会占用系统盘。请用上面的便携版，保留旧工程。 |
| 找不到启动文件，或提示缺少 FreeCAD | 确认已经解压整个 ZIP。启动文件旁边应有 `engine`、`root`、`site` 文件夹。请勿从压缩包内直接运行或单独移动启动文件。 |
| 一直显示 `Compressing the app folder to save space` | 第一次打开时这是正常的，软件正在压缩文件夹。请保持窗口打开，等软件出现。老电脑可能要等几分钟。 |
| 显示 `FormaMill needs Windows 10 version 1809 or later` | 这台电脑的 Windows 版本太旧。请先运行 Windows 更新再试，或换一台电脑。 |
| 提示空间不足或无法创建文件夹 | 检查解压目标盘是否可写、空间是否够。可以换一个空文件夹重新解压。不要删除原图纸。 |
| 系统拦截、文件损坏或校验失败 | 先停止。请可信的技术人员核对下载来源和校验值：[Windows 版](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6)（[SHA-256](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/SHA256SUMS.txt)）、[Mac 版](https://github.com/iamsikun/formamill-desktop/releases/tag/v0.1.0-preview6)（[SHA-256](https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview6/SHA256SUMS.txt)）。不要关闭安全防护。 |
| 找不到右边的尺寸栏 | 点顶部 **设计**，再单击柜子。仍然找不到时，点 **设置 → 重置工作区**。 |
| 显示“保存失败” | 保持工程打开。点顶部工程名 → **另存为…**，换到有空间、可写的位置，用新文件名保存。 |

可以这样问 ChatGPT：“我用 Windows 10，做到解压这一步，屏幕上写着……。下一步点哪里？”只发去掉私人信息的报错文字。请勿发送客户图纸、密钥、配对文件或含个人信息的截图。

<details>
<summary>离线使用、更新、卸载和图文手册</summary>

- **离线使用**　联网电脑下载对应的一个文件即可。Windows 可直接把整个解压好的文件夹带走。第一次练习无需下载模型或另装 FreeCAD。
- **更新**　先备份工程，退出软件。Windows 将新版本解压到新文件夹，保留同级的 `FormaMill-Data`。确认旧工程能打开再移除旧程序。Mac 请先备份旧版应用。
- **卸载**　退出后移除对应的程序文件夹或 Mac 应用，以及不用的旧快捷方式。保留自己的工程和导出成果。设置、助手记录和另存的凭据会保留。
- **专业 CAD 工具**　为了节省空间，Windows 版和 Mac 版都去掉了 FreeCAD 自带的一些工具：受力分析（FEM）、数控刀路（CAM）、建筑建模（BIM）、OpenSCAD、机器人（Robot）、逆向工程和插件管理器。FormaMill 的柜体设计、导出和渲染不需要它们。如果要用，请另外安装 [FreeCAD](https://www.freecad.org/downloads.php)。
- **图文手册**　Windows 在解压目录、Mac 在磁盘映像中打开 `FormaMill User Manual/index.html`。可以从第 3 章开始。安装方法请以本页为准。

</details>

### 给 ChatGPT 和其他助手

用户只发链接时，先用对方的语言问“你是第一次打开、已经拿到移动硬盘，还是用到哪一步遇到了问题？”每次只给一个操作，等用户确认画面再继续。已有文件时先看文件名，避免重复下载。按上表核对系统、版本、盘符和空间。Windows 10 符合条件可说明限制后试用。系统不符时停下。

普通聊天只能指导点击。除非用户主动要求，请跳过源码、命令行、模型和配对。能操作电脑的助手应先说明下载来源、保存位置和快捷方式变化，征得同意，按本次发布的 SHA-256 校验文件。不可索取密钥、上传图纸、绕过系统防护或开放端口。等用户重新打开练习文件，确认宽度为 650 毫米，再说练习完成。

<a id="llm"></a>

## 可选 · 在软件里使用 AI

让 ChatGPT 教你点哪里，发本页链接就够了。要让助手读取当前工程或预览修改，请先打开**新的示例工程**，让宽度从 600 毫米开始。空间紧张时请跳过本地模型。

<details>
<summary>展开 Windows 模型设置、云 API 和客户端配对说明（LLM / MCP）</summary>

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
4. 选择 `json`，点 **测试并列出模型**，按结果选择可用模式并保存。密钥存入 Windows 凭据管理器或 macOS 钥匙串。以后留空会复用密钥，要删除请点 **移除已存储的 API 密钥**。

**验证 A 或 B**　先在测试结果中确认所选模式的检查通过（`text` 可查看 `stream` 测试）。部分简单指令可由内置规则处理，单看预览不能证明模型已连接。选中示例柜，按 **Ctrl + K**，输入“把选中的柜子加宽 50 毫米，只显示提议”，选择 **请助手提出这项修改**。检查宽度是否从 600 变为 650 毫米。先看预览，练习时可直接放弃提议。若只看到命令搜索，检查设置是否保存、状态栏是否仍显示“助手 · 未启用”。

### C · 连接外部助手（MCP）

1. 打开新的示例工程，进入 **设置 → 助手与连接… → 连接 AI 客户端…**。选择本机私有目录，首次请主动选 **只读**。保持工程打开。
2. 打开生成的 `FormaMill-connect-…` 文件夹。在支持本地 STDIO 的客户端中添加服务器，照抄 `codex-mcp.toml` 中的 `command`、每个 `args` 参数和可选的 `env`。用 [Codex](https://developers.openai.com/codex/mcp/) 时，可把完整的 `[mcp_servers.formamill]` 及相关配置合并到 `%USERPROFILE%\.codex\config.toml`，保留已有配置，避免重复添加同名项。Claude Code 可使用生成的 `claude-code.json`。
3. 重新加载客户端，确认工具列表出现 FormaMill，再问“请读取 FormaMill 当前工程，告诉我柜体宽度，不做修改”。应能读到 **600 毫米**。只读仍可能把工程信息交给外部服务，先确认数据许可。
4. 要编辑请重新配对，选 **读取并提议修改**，在 FormaMill 审核批准后让客户端继续提交。关闭工程或选择 **断开客户端** 后，旧配对失效。下次用新配置替换旧条目。

普通网页聊天无法直接读取本机配对文件。若客户端没有本地 MCP 入口，请用 A 或 B。远程接入由管理员按[远程接入指南](docs/agent-remote.md) 配置 HTTPS 和 OAuth。不要公开配对文件或端口。更多操作见[设计助手指南](AI.md)和[客户端说明](docs/agent-clients.md)。

**连不上时**　连接被拒绝先查服务和端口。模型不存在就核对完整 ID。401/403 请检查密钥及权限，429 请检查额度或限速。只有模型列表并不能证明模型能完成提议，请用示例验证。

</details>

[设计助手指南](AI.md) · [模型设置](docs/agent-models.md) · [客户端配对](docs/agent-clients.md) · [效果图指南](docs/rendering.md)

## 开发与验证

[便携版构建与测试说明](docs/portable.md) · [第三方声明](THIRD_PARTY_NOTICES.md) · [源码获取](docs/SOURCE-OFFER.md)

开发环境使用 Git、uv 和 Python 3.11–3.13。在仓库根目录运行 `uv run --frozen --extra mcp python -m pytest -q`。部分测试需要 Windows 或私有样本。请勿提交客户资料、密钥或审计记录。
