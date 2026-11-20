import json
from dataclasses import dataclass, field
from typing import Any

from litgleaner.adapters.llm.local_agent_output import _Reply, _usage
from litgleaner.domain.chunker import estimate_tokens
from litgleaner.domain.errors import LitGleanerError, ModelUsage, PermanentError, TransientError
from litgleaner.ports.llm import LLMRequest, TextRequest

_ALLOWED_ITEMS = frozenset({"userMessage", "agentMessage", "reasoning"})
_FINAL_PHASES = frozenset({None, "final_answer"})
_INCOMPLETE = "Codex 没有返回完整回答，请确认登录状态后重试"
_TOOL = "Agent 尝试使用未授权工具，本次回答已停止"


@dataclass
class CodexTurn:
    """一次 app-server 回合的事件：只把最终回答的增量交给草稿，任何工具条目都终止回答。"""

    request: LLMRequest | TextRequest
    thread: str
    final_items: set[str] = field(default_factory=set)
    emitted: str = ""
    text: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    completed: bool = False

    def accept(self, message: dict[str, Any]) -> str:
        try:
            return self._accept(message)
        except LitGleanerError as error:
            error.model_usage = self._known_usage()
            raise
        except (KeyError, TypeError, AttributeError, ValueError):
            incomplete = TransientError(_INCOMPLETE)
            incomplete.model_usage = self._known_usage()
            raise incomplete from None

    def _accept(self, message: dict[str, Any]) -> str:
        if "id" in message and "method" in message:
            raise PermanentError(_TOOL)
        params = message.get("params")
        if not isinstance(params, dict) or params.get("threadId") != self.thread:
            return ""
        method = message.get("method")
        if method in {"item/started", "item/completed"}:
            return self._item(params["item"], completed=method == "item/completed")
        if method == "item/agentMessage/delta" and params["itemId"] in self.final_items:
            delta = str(params["delta"])
            self.emitted += delta
            return delta
        if method == "thread/tokenUsage/updated":
            self.usage = dict(params["tokenUsage"]["total"])
        if method == "error" and not params.get("willRetry"):
            raise TransientError(_INCOMPLETE)
        if method == "turn/completed":
            if params["turn"]["status"] != "completed" or self.text is None:
                raise TransientError(_INCOMPLETE)
            self.completed = True
        return ""

    def _item(self, item: dict[str, Any], *, completed: bool) -> str:
        kind = item["type"]
        if kind not in _ALLOWED_ITEMS:
            raise PermanentError(_TOOL)
        if kind != "agentMessage" or item.get("phase") not in _FINAL_PHASES:
            return ""
        self.final_items.add(str(item["id"]))
        if not completed:
            return ""
        self.text = str(item["text"])
        return self._remainder(self.text)

    def _remainder(self, text: str) -> str:
        if text.startswith(self.emitted):
            rest = text[len(self.emitted) :]
            self.emitted = text
            return rest
        if json.loads(text) == json.loads(self.emitted):
            return ""
        raise TransientError("Agent 流式草稿与最终回答不一致，请重新提问")

    def reply(self) -> _Reply:
        if not self.completed or self.text is None:
            raise TransientError(_INCOMPLETE)
        request = self.request
        return _Reply(
            self.text,
            f"local:codex/{request.model}",
            _usage(self.usage.get("inputTokens"), estimate_tokens(request.system + request.user)),
            _usage(self.usage.get("outputTokens"), estimate_tokens(self.text)),
        )

    def _known_usage(self) -> ModelUsage | None:
        inputs = _usage(self.usage.get("inputTokens"), -1)
        outputs = _usage(self.usage.get("outputTokens"), -1)
        if inputs < 0 or outputs < 0:
            return None
        return ModelUsage(f"local:codex/{self.request.model}", inputs, outputs, None)
