"""本机 CLI 发现与仅供论文问答的无工具调用。"""

import os
import plistlib
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from litgleaner.adapters.common.options import parse_options
from litgleaner.adapters.llm.base import parse_json_object
from litgleaner.adapters.llm.local_agent_args import (
    AgentId,
    _launch_prefix,
    agent_defaults,
    build_args,
)
from litgleaner.adapters.llm.local_agent_events import AgentEvents
from litgleaner.adapters.llm.local_agent_output import (
    _claude_reply,
    _codex_reply,
    _Reply,
)
from litgleaner.adapters.llm.local_agent_process import (
    _kill_tree,
    _run,
    _run_lines,
)
from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import LitGleanerError, ModelUsage, PermanentError, TransientError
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


@dataclass(frozen=True)
class LocalAgentInfo:
    id: str
    name: str
    installed: bool
    executable: str | None
    version: str | None
    supported: bool
    detail: str
    models: tuple[str, ...] = ()
    default_model: str | None = None
    default_effort: str | None = None


_PRESETS = (
    ("claude", "Claude"),
    ("codex", "Codex"),
    ("pi", "Pi"),
    ("antigravity", "Antigravity"),
    ("hermes", "Hermes"),
    ("qoder", "Qoder"),
)
_SUPPORTED = frozenset({"claude", "codex", "qoder"})
_QODER_COMMANDS = ("qodercli", "qoderclicn", "qoder", "qodercn")


def _executable(command: str) -> str | None:
    if found := shutil.which(command):
        return found
    home = Path.home()
    locations = (
        home / ".local/bin",
        home / ".npm-global/bin",
        home / "AppData/Roaming/npm",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
    )
    suffixes = (".cmd", ".exe", "") if os.name == "nt" else ("",)
    for location in locations:
        for suffix in suffixes:
            path = location / f"{command}{suffix}"
            with suppress(OSError):
                if path.is_file() and os.access(path, os.X_OK):
                    return str(path)
    return None


def _agent_executable(agent: str) -> str | None:
    commands = _QODER_COMMANDS if agent == "qoder" else (agent,)
    return next((path for command in commands if (path := _executable(command))), None)


def _desktop_install() -> tuple[bool, str | None]:
    installed = False
    version = None
    bundles = (
        Path("/Applications/Antigravity.app"),
        Path.home() / "Applications/Antigravity.app",
    )
    for bundle in bundles:
        if bundle.is_dir():
            installed = True
            with suppress(OSError, ValueError, plistlib.InvalidFileException):
                info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
                raw_version = (
                    info.get("CFBundleShortVersionString") if isinstance(info, dict) else None
                )
                if isinstance(raw_version, str):
                    version = raw_version[:160]
            break
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        installed |= bool(
            local and (Path(local) / "Programs/Antigravity/Antigravity.exe").is_file()
        )
    return installed, version


def discover_agents() -> tuple[LocalAgentInfo, ...]:
    """仅探测可执行程序和版本；已安装不代表已登录或模型可用。"""
    result = []
    for id_, name in _PRESETS:
        executable = _agent_executable(id_)
        version = None
        desktop_installed = False
        if id_ == "antigravity":
            desktop_installed, version = _desktop_install()
        if executable:
            try:
                code, output, _ = _run(
                    [*_launch_prefix(executable, id_), "--version"],
                    cwd=Path(tempfile.gettempdir()),
                    timeout=3,
                    limit=4096,
                )
                if code == 0 and output.strip():
                    version = output.strip().splitlines()[0][:160]
            except (OSError, PermanentError, TransientError):
                pass
        supported = id_ in _SUPPORTED
        detail = (
            "已检测到，连接后验证登录和模型"
            if executable and supported
            else "尚未安装"
            if supported
            else "暂未支持论文问答接入"
        )
        models, default_model, default_effort = agent_defaults(id_)
        result.append(
            LocalAgentInfo(
                id_,
                name,
                bool(executable) or desktop_installed,
                executable,
                version,
                supported,
                detail,
                models,
                default_model,
                default_effort,
            )
        )
    return tuple(result)


class LocalAgentOptions(FrozenModel):
    agent: AgentId
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] | None = None
    timeout_seconds: float = Field(default=180, gt=0, le=1800)
    max_output_bytes: int = Field(default=2_000_000, ge=4096, le=10_000_000)


class LocalAgentLLM:
    """一次请求一个临时会话；连续对话由领读器显式提供经过筛选的历史。"""

    def __init__(self, name: str, options: Mapping[str, Any], api_key: str | None = None) -> None:
        self.name = name
        self._options = parse_options(LocalAgentOptions, options, name)
        self._active: set[subprocess.Popen[bytes]] = set()
        self._lock = threading.Lock()

    def price(self, model: str) -> None:
        return None

    def close(self) -> None:
        with self._lock:
            for process in self._active:
                _kill_tree(process)

    def _executable(self, request: LLMRequest | TextRequest) -> str:
        if request.task != "ask":
            raise PermanentError("本机 Agent 只用于论文问答")
        executable = _agent_executable(self._options.agent)
        if executable is None:
            raise PermanentError("没有找到本机 Agent，请安装后重新检测，或切换为 API 模型")
        return executable

    def _input(self, request: LLMRequest | TextRequest) -> str:
        if self._options.agent == "qoder":
            return f"论文问答输入：\n{request.user}"
        return request.user

    def _reply(self, request: LLMRequest | TextRequest) -> _Reply:
        executable = self._executable(request)
        with tempfile.TemporaryDirectory(prefix="litgleaner-agent-") as temporary:
            directory = Path(temporary)
            args = build_args(
                executable,
                self._options.agent,
                directory,
                request,
                reasoning_effort=self._options.reasoning_effort,
            )
            try:
                code, output, _ = _run(
                    args,
                    cwd=directory,
                    text=self._input(request),
                    timeout=self._options.timeout_seconds,
                    limit=self._options.max_output_bytes,
                    active=self._active,
                    lock=self._lock,
                )
            except OSError:
                raise PermanentError("无法启动本机 Agent，请在终端检查安装后重新检测") from None
            if code != 0:
                raise PermanentError("Agent 连接失败，请在终端检查登录和模型设置后重试")
            if self._options.agent == "qoder":
                state = AgentEvents("qoder", request)
                for line in output.splitlines():
                    state.accept(line)
                return state.finish()
            if self._options.agent == "codex":
                return _codex_reply(output, request)
            return _claude_reply(output, request)

    def _response(self, reply: _Reply) -> LLMResponse:
        try:
            data = parse_json_object(reply.text, self.name)
        except LitGleanerError as error:
            error.model_usage = ModelUsage(
                reply.model,
                reply.input_tokens,
                reply.output_tokens,
                None,
            )
            raise
        return LLMResponse(data, reply.model, reply.input_tokens, reply.output_tokens, None)

    def complete(self, request: LLMRequest) -> LLMResponse:
        return self._response(self._reply(request))

    def stream(self, request: TextRequest) -> Iterator[StreamEvent]:
        # CLI 一次产出经过协议检查的完整回答，不能将思考/工具事件误当成正文。
        yield Thinking()
        try:
            reply = self._reply(request)
        except (PermanentError, TransientError) as error:
            yield StreamDone(
                f"local:{self._options.agent}/{request.model}", 0, 0, None, error=error
            )
            raise
        yield TextDelta(reply.text)
        yield StreamDone(reply.model, reply.input_tokens, reply.output_tokens, None)

    def complete_stream(self, request: LLMRequest) -> Iterator[StructuredEvent]:
        yield Thinking()
        try:
            yield from self._structured_stream(request)
        except (PermanentError, TransientError) as error:
            yield StructuredDone(error=error)

    def _structured_stream(self, request: LLMRequest) -> Iterator[StructuredEvent]:
        executable = self._executable(request)
        state = AgentEvents(self._options.agent, request)
        with tempfile.TemporaryDirectory(prefix="litgleaner-agent-") as temporary:
            directory = Path(temporary)
            args = build_args(
                executable,
                self._options.agent,
                directory,
                request,
                streaming=True,
                reasoning_effort=self._options.reasoning_effort,
            )
            lines = _run_lines(
                args,
                cwd=directory,
                text=self._input(request),
                timeout=self._options.timeout_seconds,
                limit=self._options.max_output_bytes,
                active=self._active,
                lock=self._lock,
            )
            try:
                for line in lines:
                    if delta := state.accept(line):
                        yield TextDelta(delta)
                    if state.agent == "codex" and state.reply is not None:
                        break
            except OSError:
                raise PermanentError("无法启动本机 Agent，请在终端检查安装后重新检测") from None
            finally:
                lines.close()
        yield StructuredDone(self._response(state.finish()))
