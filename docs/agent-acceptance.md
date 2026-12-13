# 设计助手验收记录

日期：2026-11-11（美国中部时间）。验收仅使用合成工程。[冻结用例](../fixtures/agent/acceptance.json)定义独立预期。原有 S-07 案例及其校验和保持不变。验收产物位于 `artifacts/release/design-assistant/evidence/`，发布包位于同目录的 `distribution/`。

| 验收层 | 结果和证据 |
|---|---|
| 自动化 | `uv run --frozen --extra mcp pytest -q`。覆盖联动分离、整排宽度保持、原生修订与编辑序号、几何偏离、提交幂等、保存失败、会话隔离、模型错误、客户端协议和远程配对。 |
| 冻结 S-07 | Qwen3 4B Instruct 2507，llama.cpp b9000，macOS ARM，兼容 HTTP 接口。英文 20/20、中文 20/20、负例 12/12；逐例核对最终工程差分。见 `frozen-ai.json`。 |
| 新规划用例 | `planning.json` 记录 4/4 通过：中英文相对尺寸、整排保持总宽和真实 Qwen 草稿。前三项的常见表达由内置规划处理。单元测试另验证左右解析及两轮联动澄清。 |
| 原生 FreeCAD 界面 | FreeCAD 1.1.4。界面预览 600→650 mm；确认时进入一条原生历史；撤销和重做生效；撤销回旧修订后旧预览仍被拒绝。手工界面与内置聊天得到相同修订。中文及空格路径保存和重开成功，直接修改原生板件被检测，切换工作台后仍只有一个 Dock。见 `macos-native-gui.json`。 |
| 真实模型到真实输出 | 从空白工程由 Qwen 创建 600×400×720 mm 地柜，并估算 PHP 草稿报价。参考工单 17 个文件，原生快照、4 个 DXF、4 个二维码标签及排料通过独立验证。Blender 4.5.4 / Cycles 三个 1920×1080 视图与同一工程修订、板件清单和文件摘要一致。见 `reference-job-readback.json`、`render-readback.json`。 |
| Codex 实聊 | macOS 打包应用及自带 MCP worker；Codex CLI 0.153.4，gpt-6-astra，ChatGPT 登录与本机配对，stdio。发现工具、读取、预览、FormaMill 确认、提交、读回 650 mm、撤销确认及读回 600 mm。起点与终点修订相同，编辑序号增加。见 `codex-cli.json`、`codex-native-gui.json`。 |
| 安装包 | macOS ARM 实际启动；macOS ARM 和 Windows x64 均完成打包，校验固定 CAD 和 Blender 安装文件、Python 3.11 目标依赖、SDK、插件资源与 ZIP CRC。见 `distribution/archive-readback.json`。新版 Windows 包尚未在物理 Windows 机器执行冷启动。 |
| 其他客户端和云端 | Claude Code、Claude Desktop 扩展、Gemini CLI 安装资源已验证；Streamable HTTP、OAuth 和远程工程隔离通过契约测试。尚未用实际 Claude/Gemini 对话、ChatGPT 桌面插件界面或三家网页客户端完成全链路。五家云 API 已有契约测试，真实云请求等待相应 API 凭据；网页连接等待目标工作区权限、HTTPS 部署及可用 OAuth IdP。详见[客户端](agent-clients.md)、[模型](agent-models.md)和[部署](agent-remote.md)矩阵。 |

复现命令：

```sh
uv sync --frozen --extra mcp
uv run --frozen --extra mcp pytest -q
uv run --frozen python -m tools.evaluate_ai fixtures/synthetic/ai-suite.json /tmp/frozen-ai.json
uv run --frozen python -m tools.evaluate_design_agent /tmp/planning.json
bash tools/package_agent_release.sh artifacts/release/design-assistant/distribution \
  artifacts/release/final-macos artifacts/release/final-windows
```

原生宏为 `tools/agent_gui.FCMacro`。通过已打包的应用启动宏，设置 `FORMAMILL_PREFERENCES_DIR` 指向空目录，`FORMAMILL_AGENT_EVIDENCE` 指向测试输出目录。设置 `FORMAMILL_AGENT_EXTENDED=1` 可运行手工编辑、原生重开、模型草稿、Blender 和工单；需要本地模型和 Blender。Codex 实聊复现方式见[客户端文档](agent-clients.md)。

现有限制：照片仅用于说明和定位，尺寸仍需实际测量或工程数据；不支持任意 CAD 脚本、自由曲面、生产资格批准。新建工程通过可信桌面完成，外部工具只能访问单独配对的已打开工程。崩溃后缺少原生标记或持久化回执的执行保持未知状态，客户端应查询后由用户处理，服务不会自动重放。
