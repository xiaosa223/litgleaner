import json
from dataclasses import dataclass
from typing import Any

from litgleaner.domain.chunker import estimate_tokens
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.llm import LLMRequest, TextRequest


@dataclass(frozen=True)
class _Reply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int


def _usage(value: object, fallback: int) -> int:
    return (
        value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else fallback
    )


def _claude_reply(output: str, request: LLMRequest | TextRequest) -> _Reply:
    try:
        return _message_reply(json.loads(output), request, agent="claude")
    except ValueError:
        raise TransientError("Claude 没有返回完整回答，请确认登录状态后重试") from None


def _message_reply(data: Any, request: LLMRequest | TextRequest, *, agent: str) -> _Reply:
    try:
        if not isinstance(data, dict) or data.get("is_error"):
            raise ValueError
        structured = data.get("structured_output") if agent == "claude" else None
        text = (
            json.dumps(structured, ensure_ascii=False) if structured is not None else data["result"]
        )
        if not isinstance(text, str):
            raise ValueError
        usage = data.get("usage") or {}
        models = data.get("modelUsage") or {}
        model = next(iter(models), request.model)
        input_estimate = estimate_tokens(request.system + request.user)
        output_estimate = estimate_tokens(text)
        input_tokens = (
            _usage(usage.get("input_tokens"), input_estimate)
            + _usage(usage.get("cache_read_input_tokens"), 0)
            + _usage(usage.get("cache_creation_input_tokens"), 0)
        )
        output_tokens = _usage(usage.get("output_tokens"), output_estimate)
        if agent == "qoder":
            input_tokens = input_tokens or input_estimate
            output_tokens = output_tokens or output_estimate
        return _Reply(
            text,
            f"local:{agent}/{model}",
            input_tokens,
            output_tokens,
        )
    except (KeyError, ValueError, TypeError, AttributeError):
        raise TransientError("Agent 没有返回完整回答，请确认登录状态后重试") from None


def _codex_reply(output: str, request: LLMRequest | TextRequest) -> _Reply:
    text = None
    usage: dict[str, Any] = {}
    completed = False
    try:
        for line in output.splitlines():
            event = json.loads(line)
            if event.get("type") in {"error", "turn.failed"}:
                raise ValueError
            item = event.get("item") or {}
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                text = item["text"]
            # CLI 将可恢复的启动/运行诊断也编码为 error item；它不是工具执行。
            # 诊断不进入正文。仍须有最终回答和 turn.completed，真正失败的
            # 顶层 error / turn.failed 在上面拒绝，不能把单独诊断当成成功。
            elif item and item.get("type") not in {"agent_message", "reasoning", "error"}:
                raise PermanentError("Agent 尝试使用未授权工具，本次回答已停止")
            if event.get("type") == "turn.completed":
                usage = event.get("usage") or {}
                completed = True
        if not completed or not isinstance(text, str):
            raise ValueError
        return _Reply(
            text,
            f"local:codex/{request.model}",
            _usage(usage.get("input_tokens"), estimate_tokens(request.system + request.user)),
            _usage(usage.get("output_tokens"), estimate_tokens(text)),
        )
    except (KeyError, ValueError, TypeError, AttributeError):
        raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试") from None
