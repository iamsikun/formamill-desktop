# 从网页助手连接 FormaMill

远程接入适用于用户主动把某个正在打开的工程连接到网页助手的场景。FormaMill 的桌面 bridge 只监听本机。桌面 worker 主动连到你指定的 HTTPS relay，只有运行 worker 时才会经该 relay 传送当前配对工程的工具请求和结果。每个配对绑定一个 OAuth 用户、一个 OAuth 客户端、一个桌面凭据、一个工程 ID 和一个打开实例。关闭再打开同一工程会得到新的实例，需要重新配对。应用修改、撤销、保存和输出仍由桌面确认。

## 部署 HTTPS relay

以下命令适用于当前源码目录。部署机使用 Python 3.11 或更新的受支持版本。relay 使用 MCP Python SDK 2.3.0 的 Streamable HTTP。HTTP 客户端和 ASGI 运行时随 SDK 安装。

```sh
python3 -m venv .remote-venv
.remote-venv/bin/python -m pip install 'mcp==2.3.0'
```

1. 在 FormaMill 打开工程。为远程 worker 创建专用桌面 MCP 配对，保留生成的私有描述文件。用该配对调用 `documents`，记下同一记录的 `document`（打开实例 ID）和 `project`（工程 ID）。
2. 在桌面 worker 所在的电脑创建独立凭据。把下面命令输出的 `id` 和 `device_digest` 放入 relay 配置。凭据文件留在桌面电脑。

   ```sh
   python -m formamill.agent_remote issue --secret-file /private/directory/device.secret
   ```

3. 在 OAuth 服务里为本配对建立资源，资源标识必须是完整的 `https://mcp.example.com/mcp/<id>`。客户端使用授权码和 PKCE S256，并提供授权服务发现。使用供应商文档给出的回调 URI，注册后把 OAuth 客户端 ID 写入配对。可以使用能固定该 ID 的预注册方式。为 relay 准备独立的 RFC 7662 introspection 客户端。OAuth 服务应在 introspection 的 JSON 响应中返回 `active`、`iss`、`sub`、`client_id`、`aud`、`exp` 和空格分隔的 `scope`。令牌可另带 `nbf`。设置 `aud` 包含完整资源 URL。若 IdP 还要求 introspection 客户端出现在 audience 里，可将该 ID 作为额外的 audience。分别授权所需的 `formamill:read`、`formamill:write` 和 `formamill:artifacts`。每个配对至少需要读取 scope。部署前请用 IdP 的管理工具核对声明，并检查用户撤销后的 introspection 结果。 [MCP 授权规范](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) · [Keycloak introspection audience 设置](https://www.keycloak.org/docs/latest/upgrading/)

保存 relay 配置，例如 `relay.json`，把占位符换成此次配对的实际值：

```json
{
  "public_origin": "https://mcp.example.com",
  "issuer": "https://identity.example.com",
  "introspection_url": "https://identity.example.com/oauth/introspect",
  "introspection_client": "formamill-introspection",
  "pairings": [
    {
      "id": "replace_with_the_generated_route_id",
      "device_digest": "replace_with_the_generated_sha256_digest",
      "subject": "the_user_sub_claim_at_the_identity_provider",
      "client_id": "the_registered_web_assistant_client_id",
      "document": "live-document-id",
      "project": "semantic-project-id",
      "tools": ["capabilities", "documents", "summary", "selection", "review", "bill", "quote", "preview", "commit", "discard", "undo", "operation_status"]
    }
  ]
}
```

将 introspection 客户端密钥放入服务账号独占的文件。在 Unix 上文件需属于运行服务的账号且没有组或其他用户权限，例如模式 `0600`。用同一版本源码运行 relay：

```sh
.remote-venv/bin/python -m formamill.agent_remote serve \
  --config /service/formamill/relay.json \
  --introspection-secret-file /service/private/introspection.secret \
  --port 8735
```

在该机器的 HTTPS 入口保留外部 `Host`、请求路径、Authorization 和 MCP 协议头。使用有效的公共证书，并关闭含请求体或认证头的代理日志。relay 只监听 `127.0.0.1`，单进程运行。以下 Caddy 配置把三个入口交给 relay。MCP 路径和 OAuth 元数据路径供网页助手访问，设备路径供桌面 worker 访问。

```caddy
mcp.example.com {
    @relay path /mcp/* /device/* /.well-known/oauth-protected-resource/mcp/*
    handle @relay {
        reverse_proxy 127.0.0.1:8735
    }
    respond 404
}
```

网页产品通常由供应商服务器调用 MCP。服务默认拒绝带 `Origin` 的请求。只有供应商明确需要时，才在 relay 配置的 `browser_origins` 列出其准确 HTTPS origin。设备接口只接受无 Origin 的调用。按部署环境对外部请求限速。

## 启动桌面 worker

在桌面电脑保存 `device.json`，`tools` 使用与 relay 相同或更窄的清单：

```json
{
  "relay": "https://mcp.example.com",
  "id": "replace_with_the_generated_route_id",
  "document": "live-document-id",
  "project": "semantic-project-id",
  "tools": ["capabilities", "documents", "summary", "selection", "review", "bill", "quote", "preview", "commit", "discard", "undo", "operation_status"]
}
```

使用装有 MCP SDK 2.3.0 的 worker Python，从 FormaMill 源码或安装目录运行：

```sh
python -m formamill.agent_remote worker \
  --config /private/directory/device.json \
  --device-secret-file /private/directory/device.secret \
  --bridge-pairing '/private/directory/远程 FormaMill.json'
```

在上述命令末尾加 `--check`，可以一次性检查 HTTPS relay、设备凭据和当前工程配对。

在网页助手的连接器设置里添加 `https://mcp.example.com/mcp/<id>`，选择 OAuth，完成登录。先读取工程和选择，然后预览，例如“将选中的柜体加宽 5 厘米”。在 FormaMill 检查修改卡片后批准。让助手提交、读回，再请求撤销。在 FormaMill 确认撤销后读回。

| 权限 | 例子 |
| --- | --- |
| `formamill:read` | `documents`、`summary`、`review`、`bill`、`operation_status` |
| `formamill:write` | `resolve` 高亮、`preview`、`commit`、`undo`、`save` |
| `formamill:artifacts` | `render`、`export_job`、`read_artifact` |

输出任务生成桌面管理的、绑定修订的产物 ID。网页助手使用该配对的 `read_artifact` 读取产物，每次最多读取 4 MiB，图片以 MCP 图像返回，其他文件以 base64 返回。第三方聊天产品如何呈现大文件取决于客户端。路径字段在 relay 输出中移除，工具不接收网页调用者指定的本机路径。

## 断开、重试和验证

- 临时断开时停止 worker。撤销时在 FormaMill 断开专用桌面配对，移除 relay 配置里的对应条目并重启服务，再取消网页插件和 IdP 授权。
- `REMOTE_DEVICE_OFFLINE` 表示 relay 未将请求交给桌面。核对 worker、网络及当前打开的工程，再重试。
- `REMOTE_OUTCOME_UNKNOWN` 或 `BRIDGE_RESULT_UNKNOWN` 表示可能已经执行。先用原操作键查询 `operation_status`，再查看当前工程。收到已应用的回执时，无需再次改动工程。应用成功而 autosave 失败时使用 `retry_save`。
- 查不到工具时检查该配对的工具清单、IdP scope、浏览器插件设置和桌面配对权限。两套同名工程要按不同的 `document` 配对。若修改了项目 ID、关闭工程或撤销本地配对，请生成新配对。
- relay 重启会清除在途队列。已投递的请求只从 relay 交接一次。FreeCAD 和桌面日志保留工程执行结果。部署后按 `fixtures/agent/acceptance.json` 记录实际账号、客户端、模型、握手版本、每步工具结果、延迟和是否撤销成功。

## 网页兼容性

官方资料核对于 2026-11-11。此表描述供应商已发布的接入条件和 FormaMill 的验证状态。

| 客户端 | 接入条件 | FormaMill 验证 |
| --- | --- | --- |
| ChatGPT 网页／Work | Plugins → Add custom MCP server，支持 Streamable HTTP 和 OAuth。工作区插件权限、工具权限与 Lockdown 影响使用。地区及语言是否开放以该账户的入口为准，官方自定义 MCP 指南未列出专门的语言限制。可登记静态 OAuth 客户端，或按授权服务支持情况使用 CIMD 或动态注册。 [自定义 MCP](https://developers.openai.com/api/docs/guides/custom-mcp-server) · [OAuth](https://developers.openai.com/plugins/build/auth) · [工作区控制](https://learn.chatgpt.com/docs/enterprise/apps-and-connectors) | SDK/relay 契约已测试。真实 ChatGPT 工作区、OAuth 部署、中文和英文聊天待验收。 |
| Claude 网页 | Customize → Connectors → Add custom connector。官方列出 Free（限一个）、Pro、Max、Ultra、Team 和 Enterprise。组织需要相应管理员或所有者开放，成员单独认证。选择预注册 OAuth 客户端，或按 IdP 能力用 Claude 发布身份或动态注册。HTTPS 必须能从 Anthropic 云访问。Claude 支持地区见官方列表，连接器文档未列单独的语言限制。 [远程连接器](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) · [地区](https://support.claude.com/en/articles/8461763-where-can-i-access-claude) | 真实 Claude 账号、网络和 OAuth 部署待验收。 |
| Gemini 网页 | 当前自定义 MCP 支持美国、18 岁以上、使用个人 Google 账号且开启 Keep Activity 的用户，仅英语。工作或学校账号目前不适用。可在 Gemini Apps Developer Mode 配置公共 HTTPS Streamable HTTP 地址，按需填写预注册 OAuth Client ID 和 Secret。 [账号与语言](https://support.google.com/gemini/answer/17209137) · [开发者模式](https://developers.google.com/connected-apps/mcp/dev-mode/usage) · [OAuth](https://developers.google.com/connected-apps/mcp/oauth) | 真实美国个人账号和 OAuth 部署待验收。 |

### ChatGPT Secure MCP Tunnel

如果只需让 ChatGPT 访问 relay，可评估 OpenAI 的官方隧道。将 relay HTTPS 入口保留在桌面 worker 和隧道客户端都能访问的私有网络，提供受信任的 TLS 证书。OAuth 登录端仍需能被用户浏览器和隧道客户端访问。使用官方 `tunnel-client`，将 `MCP_SERVER_URL` 指向该配对的完整 relay HTTPS URL。若 IdP 与 MCP 地址不同，把 IdP 的 HTTPS origin 加入 `MCP_OAUTH_TRUSTED_ORIGINS`。使用 Platform 隧道设置创建 ID、关联目标 ChatGPT 工作区，并为隧道客户端提供运行密钥。创建需要 Tunnels Read + Manage，运行客户端及在 ChatGPT 选用隧道需要 Tunnels Read + Use。在 ChatGPT 插件入口选择 Tunnel，配置 OAuth，检查授权服务器发现、令牌资源受众及同一套预览和撤销流程。此路径依赖工作区权限和实际隧道握手，仍待实测。 [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) · [客户端配置](https://github.com/openai/tunnel-client/blob/master/docs/configuration.md)

复现本地契约测试：

```sh
uv run --no-project --with 'mcp==2.3.0' --with pytest python -m pytest tests/test_agent_remote.py -q
```
