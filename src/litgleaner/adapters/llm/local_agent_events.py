import json
from dataclasses import dataclass, field
from typing import Any

from litgleaner.adapters.llm.base import token_count
from litgleaner.adapters.llm.local_agent_args import AgentId
from litgleaner.adapters.llm.local_agent_output import _codex_reply, _message_reply, _Reply
from litgleaner.domain.errors import LitGleanerError, ModelUsage, PermanentError, TransientError
from litgleaner.ports.llm import LLMRequest, TextRequest


@dataclass
class AgentEvents:
    agent: AgentId
    request: LLMRequest | TextRequest
    emitted: str = ""
    lines: list[str] = field(default_factory=list)
    blocks: dict[int, str] = field(default_factory=dict)
    reply: _Reply | None = None
    initialized: bool = False

    def accept(self, line: str) -> str:
        if not line.strip():
            return ""
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError
            try:
                if self.agent == "codex":
                    self.lines.append(line)
                    return self._codex(event)
                if self.agent == "qoder":
                    self._check_qoder_event(event)
                return self._message_event(event)
            except LitGleanerError as error:
                error.model_usage = _known_usage(event, self.agent, self.request)
                raise
        except (KeyError, ValueError, TypeError, AttributeError):
            raise TransientError("Agent 没有返回完整回答，请确认登录状态后重试") from None

    def _check_qoder_event(self, event: dict[str, Any]) -> None:
        kind, subtype = event.get("type"), event.get("subtype")
        hook_events = {"hook_started", "hook_progress", "hook_response"}
        if kind in hook_events or subtype in hook_events:
            raise PermanentError("Qoder 尝试运行钩子，本次回答已停止")
        if kind == "system" and subtype == "init":
            if any(event.get(key) != [] for key in ("tools", "mcp_servers", "plugins")):
                raise PermanentError("Qoder 未确认关闭工具或插件，本次回答已停止")
            self.initialized = True
        if kind == "result" and event.get("permission_denials"):
            raise PermanentError("Agent 尝试使用未授权工具，本次回答已停止")
        if kind == "result" and (
            subtype != "success" or event.get("is_error") is not False or self.reply is not None
        ):
            raise TransientError("Qoder 没有返回完整回答，请确认登录状态后重试")
        if kind in {"assistant", "stream_event", "result"} and not self.initialized:
            raise TransientError("Qoder 未返回会话初始化信息，本次回答已停止")

    def _message_event(self, event: dict[str, Any]) -> str:
        kind = event.get("type")
        if kind == "assistant":
            for part in event.get("message", {}).get("content", []):
                self._check_block(part)
        if kind == "result":
            self.reply = _message_reply(event, self.request, agent=self.agent)
            return self._remainder(self.reply.text)
        if kind != "stream_event":
            return ""
        inner = event["event"]
        index = inner.get("index", 0)
        if inner.get("type") == "content_block_start":
            block = inner["content_block"]
            self._check_block(block)
            self.blocks[index] = str(block.get("type", ""))
        if inner.get("type") != "content_block_delta":
            return ""
        delta = inner["delta"]
        if delta.get("type") == "text_delta":
            return self._append(str(delta["text"]))
        if delta.get("type") == "input_json_delta" and self.blocks.get(index) == "tool_use":
            return self._append(str(delta["partial_json"]))
        return ""

    def _check_block(self, block: dict[str, Any]) -> None:
        if block.get("type") in {"tool_use", "server_tool_use"} and not (
            self.agent == "claude"
            and block.get("type") == "tool_use"
            and block.get("name") == "StructuredOutput"
        ):
            raise PermanentError("Agent 尝试使用未授权工具，本次回答已停止")

    def _codex(self, event: dict[str, Any]) -> str:
        kind = event.get("type")
        if kind in {"error", "turn.failed"}:
            raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试")
        item = event.get("item") or {}
        if item and item.get("type") not in {"agent_message", "reasoning", "error"}:
            raise PermanentError("Agent 尝试使用未授权工具，本次回答已停止")
        if kind == "turn.completed":
            self.reply = _codex_reply("\n".join(self.lines), self.request)
        if kind in {"item.updated", "item.completed"} and item.get("type") == "agent_message":
            return self._remainder(str(item["text"]))
        return ""

    def _append(self, text: str) -> str:
        self.emitted += text
        return text

    def _remainder(self, text: str) -> str:
        if text == self.emitted:
            return ""
        if not self.emitted:
            return self._append(text)
        if text.startswith(self.emitted):
            return self._append(text[len(self.emitted) :])
        if json.loads(text) == json.loads(self.emitted):
            return ""
        raise TransientError("Agent 流式草稿与最终回答不一致，请重新提问")

    def finish(self) -> _Reply:
        if self.reply is None:
            raise TransientError("Agent 没有返回完整回答，请确认登录状态后重试")
        return self.reply


def _known_usage(
    event: dict[str, Any], agent: str, request: LLMRequest | TextRequest
) -> ModelUsage | None:
    usage = event.get("usage") or {}
    values = [usage.get("input_tokens"), usage.get("output_tokens")]
    if agent in {"claude", "qoder"}:
        values.extend(
            [usage.get("cache_read_input_tokens", 0), usage.get("cache_creation_input_tokens", 0)]
        )
    try:
        tokens = [token_count(value) for value in values]
    except ValueError:
        return None
    model = next(iter(event.get("modelUsage") or {}), request.model)
    return ModelUsage(
        f"local:{agent}/{model}",
        tokens[0] + sum(tokens[2:]),
        tokens[1],
        None,
    )
