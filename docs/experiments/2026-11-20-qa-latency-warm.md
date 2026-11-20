# 问答首字时间：本机 Agent 预热与低思考强度（ADR 0026 第 3 条）

日期：2026-11-20。环境：macOS（Apple Silicon），Codex CLI 0.170.0（ChatGPT 登录），Claude Code 2.1.329（订阅登录，默认模型 `claude-opus-5-5`），Qoder CN 1.1.93（`qoderclicn`，模型 Auto）。

## 结论

- Codex 改走常驻 `codex app-server` 后真正逐段输出：首句比核验完成早约 1 秒（此前 `exec` 首句约等于核验完成，ADR 0025 记录 13.31 秒）。热调用把首句中位数从 13.6 秒降到 8.6 秒。
- Claude Code 的备用进程有效：热调用首句中位数从 6.0 秒降到 3.4 秒。
- Qoder 的初始化本来只需约 0.7 秒，备用进程对首句没有可测的改善（3.7 秒对 3.7 秒），差异落在模型波动内。
- 三家的提交回显都在 25 毫秒内，与预热无关。

## 协议实测

### Codex `app-server`

`codex app-server`（默认 stdio）按行收发 JSON-RPC，消息不带 `jsonrpc` 字段。一次问答的往来（完整录制见 `tests/fixtures/structured_streaming/codex_app_server.jsonl`）：

1. `initialize`（`clientInfo`）→ 响应；随后发 `initialized` 通知。进程启动到初始化完成约 0.5 秒。
2. `thread/start`（`cwd`、`ephemeral: true`、`sandbox: "read-only"`、`approvalPolicy: "never"`、`baseInstructions`）→ 响应带 `thread.id`。首个会话约 0.25 秒，之后约 0.1 秒。
3. `turn/start`（`threadId`、`input`、`effort`、`outputSchema`）→ 立即响应 `inProgress`，随后是通知：`turn/started`、`item/started`（`userMessage`、`agentMessage`，后者带 `phase: "final_answer"`）、多条 `item/agentMessage/delta`、`item/completed`、`thread/tokenUsage/updated`、`turn/completed`（`turn.status`）。
4. 期间还有与回答无关的通知：`configWarning`、`warning`、`deprecationNotice`、`account/updated`、`account/rateLimits/updated`、`remoteControl/status/changed`。

最小提示（一句英文）在同一进程内连开三个新会话，`turn/start` 到首个增量分别为 11.8、9.0、10.0 秒；热会话里 `turn/started` 到 `userMessage` 条目仍有约 3.3 秒，之后约 6 秒才出正文，这两段在服务端，预热省不掉。

`thread/start` 响应的 `instructionSources` 列出了用户 Codex 目录下的全局 `AGENTS.md`：用户的全局指令会进入问答会话（`project_doc_max_bytes=0` 只挡项目文档）。这一点与旧的 `exec` 路径是否一致未核实。

### Claude Code 与 Qoder：备用进程是否有效

| 输入方式 | Claude Code | Qoder |
|---|---|---|
| 文本 stdin，先启动、延迟 2 秒再写入 | 写入后 3.15 秒才输出 `init`，与立即写入（3.23 秒）相同：读完 stdin 才初始化 | 未写入时约 1 秒即以退出码 42 结束 |
| 文本 stdin，延迟 8 秒 | 3 秒无输入即报错退出（`Input must be provided`） | 同上 |
| `--input-format stream-json`，立即写入 | 首个增量 6.59 秒 | 首个增量 1.85 秒 |
| `--input-format stream-json`，延迟 8 秒写入 | 首个增量 2.28 秒，`init` 在写入后 0.04 秒即出现 | 首个增量 1.48 秒 |

所以备用进程只在 `--input-format stream-json` 下成立：进程先完成初始化，再等一条 `{"type":"user","message":{...}}`，写入后关闭 stdin，回答结束即退出。实现对两家统一改用这种输入。录制见 `claude_stdin_live.jsonl`、`qoder_stdin_live.jsonl`。

## 实现要点

- Codex：适配器内一个懒启动的 `app-server` 进程，每题新开临时会话、串行执行；进程退出后下一题自动重启（会话建立前发现进程已死则换新进程重试一次）；出现工具条目、服务端请求、回合失败或调用方中途关闭时丢弃进程。
- Claude Code、Qoder：每次取用备用进程后立即补一个同参数的；系统提示、模型、思考强度或 schema 变化时丢弃旧备用；带图片的提问不用备用。
- 空闲 10 分钟（`idle_seconds`）回收；新的本机 Agent 客户端出现（配置变化或连接测试）时回收旧客户端的预热进程；常驻服务 `stop()` 关闭全部预热进程。
- 未设置思考强度时传 `low`（Codex 的 `turn/start.effort`、Claude 的 `--effort`、Qoder 的 `--reasoning-effort`），用户设置了按用户的。

## 端到端耗时

`scripts/probe_qa_latency.py --route <agent> --mode cold|warm --effort default --repetitions 3`：一次性数据目录里的真实领读器服务，一段合成原文，一个中文问题，要求回答带可核验引文；三次全部完成且引文核验通过。冷调用在每次提问前关闭所有预热进程；热调用先提一次不计时的问题。单位毫秒，取三次中位数。

| Agent | 调用 | 提交回显 | 首个草稿 | 首句草稿 | 核验完成 |
|---|---|---:|---:|---:|---:|
| Codex | 冷 | 21 | 13065 | 13629 | 14762 |
| Codex | 热 | 18 | 7987 | 8628 | 9702 |
| Claude Code | 冷 | 18 | 5779 | 5981 | 7731 |
| Claude Code | 热 | 22 | 2597 | 3352 | 3898 |
| Qoder | 冷 | 19 | 3470 | 3680 | 5090 |
| Qoder | 热 | 19 | 3487 | 3692 | 5257 |

各次原始值（首句 / 核验完成）：Codex 冷 15006/16088、13629/14762、11772/12919，热 9547/10781、8499/9631、8628/9702；Claude 冷 6244/7950、5981/7731、5749/7517，热 2336/3463、3586/6061、3352/3898；Qoder 冷 3191/4281、3680/5090、3980/5552，热 4376/5819、3692/5257、3532/4763。

## 未验证

- 备用进程长时间等待：Qoder 等 120 秒后写入仍正常回答（首个增量 1.0 秒）。Claude Code 的长等待未能测成：本轮实测把订阅的五小时额度用满，之后启动的备用进程在等待中收到 `rate_limit_event`（`status: "rejected"`）即退出（12、20、40 秒三次相同），无法区分空闲超时和额度拒绝；额度恢复后需复测 60 秒到 10 分钟的等待。实现在取用前检查进程存活，已退出的备用会换成冷启动；检查之后才失效的，该题失败。
- API 提供方的 `ask` 未改默认思考强度：现有 OpenAI 兼容、Anthropic、Gemini 适配器只通过用户配置的 `extra_body` 传专有参数，没有按任务的 effort 选项；对不支持该参数的模型强加会直接报错。
- Windows 上的进程组回收与 `.cmd` 包装启动 `app-server`。
- 样本只有一段合成原文、每格三次，模型侧波动（Claude 热调用第二次 6.1 秒）未排除。
