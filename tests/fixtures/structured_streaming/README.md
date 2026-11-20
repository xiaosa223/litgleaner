# 结构化流契约夹具

## 手工构造的输出流

以下文件是手工构造的离线协议事件，不是线上模型调用录制。字段与现有文本流契约保持一致，回答统一为 `{"answer":"论文"}`。

- `chat.sse`：Chat Completions 的 `choices[].delta.content`、结束原因与独立 usage 事件。
- `anthropic.sse`：Messages 的 `message_start`、`content_block_delta`、`message_delta`、`message_stop`。
- `claude.jsonl`：Claude Code 的 `stream_event` 文本增量和最终 `result.structured_output`。
- `qoder.jsonl`：Qoder CLI 的无工具 `system.init`、正文增量和最终 `result`；基于 Qoder CN 1.1.91 实测协议构造。

## 线上录制（2026-11-20，本机已登录的 CLI，每家一题最小提示）

每行是 `{"dir": "send" | "recv", "msg": ...}`，按实际收发顺序。录制后去掉了本机路径、主机名、账户额度与配置告警通知，其余字段原样保留。回答统一为 `{"answer":"论文"}`，思考强度 `low`。

- `codex_app_server.jsonl`：Codex CLI 0.170.0 `codex app-server`（stdio JSON-RPC）：`initialize` → `initialized` → `thread/start`（`ephemeral`、`read-only`、`approvalPolicy: never`、`baseInstructions`）→ `turn/start`（`effort`、`outputSchema`）→ `item/started`、逐段 `item/agentMessage/delta`、`item/completed`、`thread/tokenUsage/updated`、`turn/completed`。
- `claude_stdin_live.jsonl`：Claude Code 2.1.329 `--print --input-format stream-json --output-format stream-json`：第一行是写入 stdin 的 `user` 消息，其后是 stdout 事件（`system.init`、`stream_event` 增量、`StructuredOutput` 工具块、`result.structured_output`）。`init` 里的子 Agent 名单已清空。
- `qoder_stdin_live.jsonl`：Qoder CN 1.1.93 同样以 stream-json 输入调用：`system.init`（`tools`、`mcp_servers`、`plugins` 均为空）、`hook_diagnostics`、正文增量和最终 `result`。

`tests/helpers/fake_local_agent.py` 回放这三份录制，作为测试里的假 CLI 与假 app-server。
