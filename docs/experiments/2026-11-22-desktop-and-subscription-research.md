# 桌面应用与订阅调研（2026-11-22）

为 [ADR 0030](../adr/0030-electron-desktop-app.md)、[ADR 0031](../adr/0031-chatgpt-plan-and-magpie.md) 做的调研。只读源码和官方页面，没有运行这些项目，也没有调用订阅。

## 读了什么

| 对象 | 版本 | 重点 |
|---|---|---|
| T3 Code（github.com/pingdotgg/t3code，MIT） | commit `15d945f`（2026-11-21） | `apps/desktop`（Electron 44、electron-builder、electron-updater）、`apps/server/src/provider`、`apps/server/src/textGeneration` |
| Magpie（github.com/yetone/magpie，MIT） | commit `e5c2eb9`（2026-11-22） | README、`docs/integrating.md` |
| Anthropic | 2026-11-22 读取 | code.claude.com/docs/en/legal-and-compliance；support.claude.com 文章 15036540 |
| OpenAI | 2026-11-22 读取 | Sign in with ChatGPT 条款（2026-11-04 生效）；developers.openai.com/siwc 下的开源接入、模型与推理、预览限制、登录页；Codex app-server 文档 |

## T3 Code 怎么接本机 agent

- **Codex**：两条路。一是驱动用户本机的 `codex app-server`；二是 T3 自己实现 SIWC 登录（`CodexChatGptAuth.ts`：`dynamic_agent_client`、`agent_name_hint: "T3 Code"`、作用域含 `chatgpt.tokens.use.direct`），再把令牌经命令式认证交给它管理的 Codex 进程（`CodexManagedRuntime.ts`）。用户不需要先登录 Codex CLI。
- **Claude**：用 Claude Agent SDK 启动用户本机的 `claude` 可执行文件，沿用其登录；多账号靠不同的 `CLAUDE_CONFIG_DIR`。
- **其他**：ACP 驱动接 Antigravity、Kiro、OpenCode 等。
- **文本生成**（标题、提交说明）：默认让 agent 生成，也可以配只写文本的 API“文本生成器”。Codex 文本生成会逐个禁用用户配置的 MCP 服务，理由是“用户的 MCP 服务可能根据提示执行操作”，与拾穗 `local_agent_args.py` 的做法一致。
- **不适用于拾穗的部分**：线程编排、worktree 和 git、远程环境与 T3 Connect、手机端、多 agent 交接、终端、分享链接。

## Magpie 是什么

本地网关，默认 `127.0.0.1:3425`，同时提供 OpenAI Chat、OpenAI Responses、Anthropic Messages、Gemini 接口并互相转换。它读取各 agent 的登录状态（Claude Code 和 Codex 的文件、钥匙串）把订阅变成提供方；Claude 订阅通过“驱动真实的本地 `claude` 并经 MCP 桥接工具”实现。给第三方应用的接入方式：读 `~/.config/magpie/settings.json` 的 `port`（只读），`GET /api/hello` 返回 `{"name":"magpie",...}`，key 写 `magpie-<应用名>` 以便在用量中单独统计。

本机 `config/llm.yaml` 的 `custom` 提供方已经指向这个网关。

## 订阅条款要点

**Anthropic**（法律合规页，未标日期；support 文章最新通知 2026-10-07）：

- “Anthropic does not permit third-party developers to offer Claude.ai login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users.”
- “developers may not collect, store, or intermediate Claude.ai credentials or session tokens”。
- 允许“an end user from signing in to the unmodified Claude Code binary with their own Claude subscription”。
- 2026-06-15 通知：Agent SDK、`claude -p` 和第三方应用的使用仍计入订阅额度；2026-10-07 通知：新增的月度 API 额度只在使用关联的 Console API key 时适用。

**OpenAI SIWC**：

- 开源、本机运行的应用可以请求使用用户的 ChatGPT 订阅调用 Responses API；令牌持久化必须在本机、由用户控制；请求须来自用户的操作或经明确授权的自动化，后台使用前要取得明确同意；用户不必向应用付费；不得把订阅提供给其他工具或其他用户，不得轮换、合并账号绕过限额。
- 直接调用：`Authorization: Bearer <access_token>` 发到 `POST https://api.openai.com/v1/responses`，每次 `store: false`、`stream: true`；不要指向 ChatGPT 的 `backend-api`。
- 预览限制：不支持 `temperature`、`top_p`、`max_output_tokens` 等字段；system 角色的消息会被拒绝，用 `instructions`；不支持文件检索、代码解释器等托管工具。
- 额度错误：`response.failed` 带 `subscription_sharing_usage_limit_exceeded` 或 `subscription_sharing_usage_unavailable`。
- 登录：授权码 + PKCE，回调用 `127.0.0.1`；访问令牌有效期 3600 秒。
- 拿 Codex 自己的登录凭据（app-server 的 `chatgpt` 认证模式）“has never been permitted for commercial or hosted services”，官方建议迁移到 SIWC。

## 未核实

- SIWC 下 Responses 的 `text.format` 结构化输出是否可用。
- 回调端口随服务随机端口变化时，已签发的 `oaiapp_` 编号能否接受新端口（T3 在注册记录里保存 `redirectUri`）。
- SIWC 的界面规范、令牌刷新与错误恢复页面没有读。
- Tauri 在 macOS 上能否正常运行 EmbedPDF（没有试，选 Electron 后不再需要）。
