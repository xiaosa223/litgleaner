# ADR 0031：用 ChatGPT 订阅登录作为模型提供方，检测本机 Magpie

- 状态：已接受（2026-11-22，用户决定订阅可用于用户主动发起的任务）
- 修订：ADR 0008 第 1 条的适用范围（只约束本机 agent）；ARCHITECTURE.md 第 1、15.2、15.3、16 节；REQUIREMENTS.md R20
- 依据：[桌面应用与订阅调研](../experiments/2026-11-22-desktop-and-subscription-research.md)

## 背景

很多研究者不愿按 token 付费，但已经有 ChatGPT 或 Claude 订阅。ADR 0008 只允许本机 agent 接 `ask`，理由是 agent 自带读文件的工具，论文里的提示注入可能让它读到本机文件。

调研发现三条路（2026-11-22 核实官方页面）：

- **OpenAI“Sign in with ChatGPT”（SIWC）**：开源、在用户本机运行的应用，可以经用户授权直接用其 ChatGPT 订阅调用 `POST https://api.openai.com/v1/responses`。这是普通的模型接口，没有工具，不存在 ADR 0008 的问题。条款（2026-11-04 生效，预览阶段）要求：token 只存在用户本机；请求来自用户自己的操作，后台使用要先取得明确同意；用户不必付费；不得把订阅提供给其他工具或其他用户；登录时用本应用自己的名字，按钮写“Continue with ChatGPT”。读取 Codex 自己保存的登录凭据不是认可的做法。
- **Claude 订阅**：Anthropic 禁止第三方收集或转用 Claude 账号凭据；用户用自己的订阅登录未修改的 Claude Code 是允许的。拾穗已按 ADR 0018 调用用户本机的 `claude`，保持不变。
- **Magpie**：用户自己安装的本地网关（默认 `127.0.0.1:3425`），把 API key 和用户登录的订阅统一成 OpenAI、Anthropic、Gemini 兼容接口。是否经它使用订阅、使用谁的订阅，是用户在 Magpie 里的选择。

## 决定

1. **新增协议 `openai_chatgpt_plan`**（`adapters/llm/`），实现现有 `LLM` 端口和 `StructuredStream`，流程、网关、提示词不感知它是订阅：
   - 请求按 SIWC 的要求发：每次 `stream: true`、`store: false`；系统提示放 `instructions`，不用 system 角色的消息；不发 `max_output_tokens`、`temperature` 等不支持的字段。
   - 模型列表取 `GET /v1/models` 中 `visibility == "list"` 的条目（复用 ADR 0013 的模型发现）。
   - 结构化输出照常由网关按 JSON Schema 校验；接口是否支持 `text.format` 在实现时实测，不支持就走提示词约束（等同 `structured: prompt`）。
   - 额度用完（`subscription_sharing_usage_limit_exceeded`、`subscription_sharing_usage_unavailable`）映射为统一的额度错误，界面提示“订阅额度已用完”，并给出改用 API 的入口。
2. **登录由拾穗自己完成**：常驻服务实现 OAuth 授权码 + PKCE，回调地址用 `127.0.0.1` 环回地址；首次登录用 `client_id=dynamic_agent_client`、`agent_name_hint=LitGleaner`，以及数据目录里随机生成的主机标识 `ext_agent_host_id`（不含用户信息），之后复用签发的 `oaiapp_` 编号。刷新令牌存入 `SecretStore`，日志和界面不显示。设置页“模型”一节提供“Continue with ChatGPT”按钮和退出登录。不读取 Codex、Claude Code 或其他应用保存的凭据。
3. **只接用户主动发起的任务**：`ask`、`translate`、`guide`、`evaluate`、`draft`、`profile`、`map`、`outline`。这些任务的每次调用都来自用户在领读器里的一次点击或确认。自动或成批运行的任务（`triage`、`extract`、`assess`、`relate`）由配置校验拒绝路由到这个协议，仍走 API 提供方；没有 API 时照常保持待处理。
4. **额度取代美元**：账本记录 `cost_usd=None` 和 token（ADR 0013、0018 的未知价格规则），提供方可设每日调用上限，界面显示“ChatGPT 订阅：今日 N 次”。
5. **不做网关**：拾穗不对外提供任何把订阅转给其他程序的接口；只读 MCP 也不代为调用模型。
6. **检测本机 Magpie**：设置页读取 Magpie 的 `settings.json` 拿到端口（只读，缺省 3425），用 `GET /api/hello` 确认是 Magpie 后，提供一键接入：协议 `openai_chat`，地址 `http://127.0.0.1:<端口>/v1`，key 为 `magpie-litgleaner`（Magpie 用它在用量里单独统计拾穗），模型从 `/v1/models` 列出。对拾穗来说它是普通的 OpenAI 兼容提供方，所有任务都可以用；界面提示“经 Magpie 使用订阅时，后台任务也会消耗该订阅额度”。没有检测到 Magpie 时不显示。
7. **机械检查**：`tests/architecture/` 禁止 `src/` 出现其他应用凭据文件的路径（如 Codex 的 `auth.json`、Claude Code 的 `.credentials.json`）；`application`、`ports` 的厂商名正则加入 `chatgpt`、`magpie`。

## 后果

- 有 ChatGPT 订阅的用户，问答、翻译、导读、回答评价、起草检索式都可以不付 API 费用；初筛、提取、评估、论文关系仍需要 API 或经 Magpie 等网关。
- ADR 0008 第 1 条“本机 agent 只能接 `ask`”继续约束 Claude Code、Codex CLI、Qoder 等 agent，不约束本协议。
- SIWC 处于预览阶段，接口和条款可能变化；契约测试录制真实往来，条款变化时先改本 ADR。
- 数据去向（第 15.3 节）新增一行：选择 ChatGPT 订阅时，对应任务的输入发往 OpenAI。
- 用户需要能访问 `api.openai.com` 和 `auth.openai.com`；访问不了的地区用其他提供方。
