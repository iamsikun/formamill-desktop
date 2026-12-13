# FormaMill 模型连接

2026-11-11 核对下表的官方接口。桌面模型适配器通过 Python 标准库调用各家 REST 和 SSE 接口，可以在 FreeCAD 的 Python 中直接运行，无需安装模型厂商的 Python SDK。运行本地模型需要单独安装模型运行时并下载或导入模型。

在设计助手的模型设置里选择提供方，填写服务地址和模型 ID。可以从服务端获取模型列表，也可手动输入。连接诊断使用合成数据验证模型是否能返回 JSON、调用工具、流式返回文字、识别图片及读取较早一轮的信息。诊断反映当前模型和服务端配置。多轮测试只验证给定长度的上下文，不能确定最大窗口。失败的模型能力可以通过切换模式或模型处理。

- **结构化 JSON** 适合支持结构化输出的模型。
- **原生工具** 适合能可靠发出函数调用的模型。
- **文本 JSON** 用于兼容仅能输出文本的服务。FormaMill 要求返回一个 JSON 对象，再执行相同的工程校验。模型输出中的说明文字和图片不能作为制造尺寸依据。

本地默认连接环回地址。局域网连接需要启用相应选项并填写私有 IP。需要 API 密钥的局域网服务应使用可信证书提供 HTTPS。选择云提供方会把当前请求所需的对话和工程上下文发送至该提供方的 HTTPS 接口。模型连接失败后，在设置里选择其他模型或提供方。

密钥通过 macOS Keychain 或 Windows Credential Manager 保存。脚本可以读取常见的提供方环境变量。普通配置文件只保存提供方、地址、模型和模式等非密钥设置。旧有 `FORMAMILL_LLM_ENDPOINT` 和 `FORMAMILL_LLM_MODEL` 可以覆盖本机配置。

| 提供方 | 使用的接口及已知限制 | 实际验证 |
| --- | --- | --- |
| Ollama | `/v1/chat/completions` 和 `/v1/models`。工具、图片和 JSON 约束依赖模型和运行时版本。 [官方兼容文档](https://docs.ollama.com/api/openai-compatibility) | 接口契约测试。本机安装的 Ollama 0.14.2 首次启动需在用户目录生成密钥，当前验证环境无法完成初始化。 |
| LM Studio | `/v1/chat/completions` 和 `/v1/models`。模型模板会影响工具调用质量。 [官方工具文档](https://lmstudio.ai/docs/developer/openai-compat/tools) · [结构化输出](https://lmstudio.ai/docs/developer/openai-compat/structured-output) | 接口契约测试。 |
| llama.cpp 与手动兼容服务 | `/v1/chat/completions` 和 `/v1/models`。模型模板应支持工具调用，图像需要视觉模型及对应 projector。 [官方服务端文档](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) | macOS ARM，llama.cpp b9000（`1a03cf47f`），Qwen3 4B Instruct 2507 GGUF。模型列表、结构化 JSON、原生工具、SSE 文字、多轮上下文通过。当前模型的图像诊断失败。 |
| OpenAI | REST v1 Responses。调用官方 API 需要 Platform API 密钥。工具结果按 `call_id` 回传，必要的会话上下文在内存中续接。 [Responses API](https://developers.openai.com/api/reference/responses/overview) · [API 密钥](https://developers.openai.com/api/docs/guides/api-keys) | 接口契约测试，真实验证需要有用量权限的 API 密钥。 |
| Anthropic | REST Messages，`anthropic-version: 2026-10-21`。新版本省略采样参数；官方 Python SDK 对应的首个版本是 2.0.0。 [官方迁移文档](https://platform.claude.com/docs/en/api/migration-2026-10-21) · [结构化输出](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) | 接口契约测试，真实验证需要有用量权限的 API 密钥。 |
| Google | Gemini Interactions REST v1。客户端保留模型生成的步骤并回传，设置 `store: false`。 [版本与能力](https://ai.google.dev/gemini-api/docs/api-versions) · [无状态工具调用](https://ai.google.dev/gemini-api/docs/function-calling#stateless_function_calling) | 接口契约测试，真实验证需要有用量权限的 Gemini API 密钥。 |
| DeepSeek | REST Chat Completions。JSON 模式约束输出为对象，字段由 FormaMill 校验。多轮原生工具会回传服务要求的历史信息。 [官方接口](https://api-docs.deepseek.com/api/create-chat-completion/) · [JSON 模式](https://api-docs.deepseek.com/guides/json_mode/) · [图片输入](https://api-docs.deepseek.com/guides/vision/) | 接口契约测试，真实验证需要有用量权限的 API 密钥。 |
| Kimi | REST v1 Chat Completions。模型之间的 JSON Schema 支持不同。K3 系列保留推理上下文并使用低推理档位控制用量。 [官方接口](https://platform.kimi.ai/docs/api/chat) · [结构化输出](https://platform.kimi.ai/docs/guide/response_format) | 接口契约测试，真实验证需要有用量权限的 API 密钥。 |

复杂工程 schema 包含可选字段和动态键。提供方的严格输出格式无法表达这些字段时，适配器使用 JSON 对象模式或带 schema 的文本提示，随后仍执行原始命令 schema 和工程约束。

### 使用 ChatGPT 订阅调用模型

官方 Sign in with ChatGPT 为符合条件的开源桌面客户端和 ChatGPT Plus/Pro 用户提供直接推理的预览接口。首次授权使用动态客户端注册、浏览器同意、PKCE 和环回回调。当前接口要求无状态 SSE，不支持本项目用于执行循环的 `max_output_tokens` 参数，并且有单独的工具声明限制。FormaMill 的内置 OpenAI 提供方目前使用 Platform API 密钥。使用 ChatGPT/Codex 操作 FormaMill 工具时遵循该客户端自己的登录及工作区权限。 [开源客户端登录](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [预览限制](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) · [Codex 登录](https://learn.chatgpt.com/docs/auth)

### 复现模型诊断

开发者可以从仓库根目录运行：

```sh
uv run --frozen python -m pytest tests/test_agent_providers.py
```

在有 llama.cpp 和 Qwen3 4B Instruct 2507 GGUF 的 macOS 开发机上：

```sh
llama-server --host 127.0.0.1 --port 11539 --model path/to/qwen3-instruct.gguf \
  --alias formamill-qwen3 --ctx-size 8192 --parallel 2 --jinja \
  --device none --fit off --no-op-offload --threads 6
```

在另一个终端执行：

```sh
FORMAMILL_LLM_ENDPOINT=http://127.0.0.1:11539/v1/chat/completions \
FORMAMILL_LLM_MODEL=formamill-qwen3 \
uv run --frozen python -c 'from formamill.agent_providers import Provider, load_config; import json; print(json.dumps(Provider(load_config()).diagnose(timeout=150), ensure_ascii=False, indent=2))'
```

测试机通过模型列表、结构化 JSON（0.871 秒，23 tokens）、原生工具（3.129 秒，185 tokens）、SSE 文字（0.960 秒，17 tokens）和 6,030 字符多轮测试（28.679 秒，1,406 tokens）。这里运行的是 CPU 模式，可用的 Metal 环境可以省略 CPU 限制参数。云端模型端到端验证尚缺真实 API 凭据。
