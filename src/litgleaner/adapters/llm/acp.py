import threading
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from litgleaner.adapters.common.options import parse_options
from litgleaner.adapters.llm.acp_presets import PRESETS, launch_command, process_environment
from litgleaner.adapters.llm.acp_transport import AcpTransport
from litgleaner.adapters.llm.base import parse_json_object, schema_instruction
from litgleaner.adapters.llm.local_agent_output import _Reply
from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.llm import (
    LLMRequest,
    LLMResponse,
    StreamDone,
    StreamEvent,
    StructuredDone,
    StructuredEvent,
    TextDelta,
    TextRequest,
    Thinking,
)


class AcpOptions(FrozenModel):
    preset: Literal["codex", "claude_code", "deepseek_harness", "custom"] = "codex"
    command: str | None = Field(default=None, min_length=1)
    args: tuple[str, ...] = ()
    timeout_seconds: float = Field(default=180, gt=0, le=1800)
    max_output_bytes: int = Field(default=2_000_000, ge=4096, le=10_000_000)
    max_calls_per_day: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def _custom_command(self) -> "AcpOptions":
        if self.preset == "custom" and (not self.command or not self.command.strip()):
            raise ValueError("custom ACP requires a non-empty command")
        if any(not argument.strip() for argument in self.args):
            raise ValueError("ACP arguments must not be blank")
        return self


class AcpLLM:
    def __init__(
        self,
        name: str,
        options: Mapping[str, Any],
        api_key: str | None = None,
        *,
        data_dir: Path | None = None,
    ) -> None:
        self.name = name
        self.options = parse_options(AcpOptions, options, name)
        self.directory = (data_dir or Path.home() / ".litgleaner") / "acp-empty"
        self._lock = threading.Lock()
        self._active: set[AcpTransport] = set()
        self._day = datetime.now(UTC).date()
        self._calls = 0

    def price(self, model: str) -> None:
        return None

    def _reserve(self) -> None:
        with self._lock:
            today = datetime.now(UTC).date()
            if today != self._day:
                self._day, self._calls = today, 0
            if (
                self.options.max_calls_per_day is not None
                and self._calls >= self.options.max_calls_per_day
            ):
                raise PermanentError("ACP 每日调用次数已达上限")
            self._calls += 1

    def _directory(self) -> Path:
        if self.directory.is_symlink():
            raise PermanentError("ACP 工作目录不能是符号链接")
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        if any(self.directory.iterdir()):
            raise PermanentError("ACP 工作目录必须为空")
        return self.directory.resolve()

    def _reply(self, request: LLMRequest | TextRequest) -> _Reply:
        if request.task != "ask":
            raise PermanentError("本机 Agent 只用于论文问答")
        self._reserve()
        directory = self._directory()
        options = self.options
        command, args = PRESETS.get(options.preset, (options.command or "", options.args))
        env = process_environment(options.preset)
        prompt = request.system + "\n\n" + request.user
        if isinstance(request, LLMRequest):
            prompt += schema_instruction(request.schema)
        try:
            transport = AcpTransport(
                launch_command(command, args, env),
                directory,
                env,
                options.timeout_seconds,
                options.max_output_bytes,
            )
        except OSError as error:
            raise PermanentError("无法启动 ACP 程序") from error
        with self._lock:
            self._active.add(transport)
        try:
            result = transport.turn(directory, prompt)
            text = "".join(transport.text)
            usage = result.get("usage", transport.usage)
            return _Reply(
                text,
                request.model,
                _tokens(usage, "inputTokens", prompt),
                _tokens(usage, "outputTokens", text),
            )
        finally:
            transport.close()
            with self._lock:
                self._active.discard(transport)

    def complete(self, request: LLMRequest) -> LLMResponse:
        return self._response(self._reply(request))

    def _response(self, reply: _Reply) -> LLMResponse:
        return LLMResponse(
            parse_json_object(reply.text, self.name),
            reply.model,
            reply.input_tokens,
            reply.output_tokens,
            None,
        )

    def stream(self, request: TextRequest) -> Iterator[StreamEvent]:
        yield Thinking()
        reply = self._reply(request)
        yield TextDelta(reply.text)
        yield StreamDone(reply.model, reply.input_tokens, reply.output_tokens, None)

    def complete_stream(self, request: LLMRequest) -> Iterator[StructuredEvent]:
        yield Thinking()
        reply = self._reply(request)
        response = self._response(reply)
        yield TextDelta(reply.text)
        yield StructuredDone(response)

    def close(self) -> None:
        with self._lock:
            active = tuple(self._active)
        for transport in active:
            transport.close()


def _tokens(usage: object, key: str, text: str) -> int:
    value = usage.get(key) if isinstance(usage, dict) else None
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        else max(1, len(text) // 4)
    )
