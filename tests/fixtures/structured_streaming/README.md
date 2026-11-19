# 结构化流契约夹具

这些文件是手工构造的离线协议事件，不是线上模型调用录制。字段与现有文本流契约保持一致，回答统一为 `{"answer":"论文"}`。

- `chat.sse`：Chat Completions 的 `choices[].delta.content`、结束原因与独立 usage 事件。
- `anthropic.sse`：Messages 的 `message_start`、`content_block_delta`、`message_delta`、`message_stop`。
- `claude.jsonl`：Claude Code 的 `stream_event` 文本增量和最终 `result.structured_output`。
- `codex.jsonl`：Codex exec JSONL 的累计 `item.updated`、最终 `item.completed` 和 `turn.completed`。若 CLI 不报告中间 item 更新，实现只在 `item.completed` 发出完整文本。
- `qoder.jsonl`：Qoder CLI 的无工具 `system.init`、正文增量和最终 `result`；基于 Qoder CN 1.1.91 实测协议构造。

本机只读核对：Claude Code 2.1.325 的 `--help` 明确提供 `--output-format stream-json`、`--include-partial-messages`、`--verbose`；Codex CLI 0.167.1 的 `exec --help` 明确提供 `--json`（stdout JSONL 事件）。未调用真实模型，不能据此认定当前登录、提供方或 CLI 版本会实际发送正文增量。
