"""本机 CLI 发现与仅供论文问答的无工具调用。"""

import os
import plistlib
import shutil
import tempfile
from collections.abc import Generator, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from litgleaner.adapters.common.options import parse_options
from litgleaner.adapters.llm.acp import AcpLLM
from litgleaner.adapters.llm.acp_presets import AGENTS, PRESETS, process_environment
from litgleaner.adapters.llm.acp_presets import executable as acp_executable
from litgleaner.adapters.llm.base import parse_json_object
from litgleaner.adapters.llm.local_agent_args import (
    AgentId,
    _launch_prefix,
    agent_defaults,
)
from litgleaner.adapters.llm.local_agent_codex import CodexAppServer
from litgleaner.adapters.llm.local_agent_output import _Reply
from litgleaner.adapters.llm.local_agent_process import _run
from litgleaner.adapters.llm.local_agent_standby import Standby, cli_turn
from litgleaner.adapters.llm.local_agent_warm import WARM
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
    ("acp_codex", "Codex ACP"),
    ("acp_claude", "Claude Code ACP"),
    ("acp_dsh", "DeepSeek Harness ACP"),
)
_SUPPORTED = frozenset({"claude", "codex", "qoder", *AGENTS})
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
    if agent in AGENTS:
        preset = AGENTS[agent]
        command = PRESETS[preset][0]
        return _executable(command) or acp_executable(command, process_environment(preset))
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
    """仅探测可执行程序和版本；已安装不代表已登录或模型可用。各家互不依赖，并行探测。"""
    with ThreadPoolExecutor(max_workers=len(_PRESETS)) as pool:
        return tuple(pool.map(_probe_agent, _PRESETS))


def _probe_agent(preset: tuple[str, str]) -> LocalAgentInfo:
    id_, name = preset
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
    return LocalAgentInfo(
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


class LocalAgentOptions(FrozenModel):
    agent: AgentId
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] = "low"
    timeout_seconds: float = Field(default=180, gt=0, le=1800)
    max_output_bytes: int = Field(default=2_000_000, ge=4096, le=10_000_000)
    idle_seconds: float = Field(default=600, gt=0, le=86400)
    data_dir: str | None = None


def close_local_agents() -> None:
    WARM.close_all()


class LocalAgentLLM:
    """每题一个临时会话；预热进程只省启动，连续对话仍由领读器显式提供筛选后的历史。"""

    def __init__(self, name: str, options: Mapping[str, Any], api_key: str | None = None) -> None:
        self.name = name
        self._options = parse_options(LocalAgentOptions, options, name)
        self._acp = self._build_acp()
        self._codex = CodexAppServer(
            idle_seconds=self._options.idle_seconds, line_limit=self._options.max_output_bytes
        )
        self._standby = Standby(
            idle_seconds=self._options.idle_seconds, limit=self._options.max_output_bytes
        )
        WARM.recycle_all()

    def _build_acp(self) -> AcpLLM | None:
        preset = AGENTS.get(self._options.agent)
        if preset is None:
            return None
        directory = Path(self._options.data_dir) if self._options.data_dir else None
        return AcpLLM(
            self.name,
            {
                "preset": preset,
                "timeout_seconds": self._options.timeout_seconds,
                "max_output_bytes": self._options.max_output_bytes,
            },
            data_dir=directory,
        )

    def price(self, model: str) -> None:
        return None

    def recycle(self) -> None:
        self._codex.recycle()
        self._standby.recycle()

    def close(self) -> None:
        if self._acp is not None:
            self._acp.close()
        self._codex.close()
        self._standby.close()

    def _executable(self, request: LLMRequest | TextRequest) -> str:
        if request.task != "ask":
            raise PermanentError("本机 Agent 只用于论文问答")
        executable = _agent_executable(self._options.agent)
        if executable is None:
            raise PermanentError("没有找到本机 Agent，请安装后重新检测，或切换为 API 模型")
        return executable

    def _turn(self, request: LLMRequest | TextRequest) -> Generator[str, None, _Reply]:
        executable = self._executable(request)
        effort, timeout = self._options.reasoning_effort, self._options.timeout_seconds
        agent = self._options.agent
        if agent not in {"codex", "claude", "qoder"}:
            raise PermanentError("请通过 ACP 连接此 Agent")
        try:
            if agent == "codex":
                return (
                    yield from self._codex.turn(executable, request, effort=effort, timeout=timeout)
                )
            return (
                yield from cli_turn(
                    self._standby, executable, agent, request, effort=effort, timeout=timeout
                )
            )
        except OSError:
            raise PermanentError("无法启动本机 Agent，请在终端检查安装后重新检测") from None

    def _reply(self, request: LLMRequest | TextRequest) -> _Reply:
        if self._acp is not None:
            return self._acp._reply(request)
        turn = self._turn(request)
        while True:
            try:
                next(turn)
            except StopIteration as done:
                reply: _Reply = done.value
                return reply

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
        if self._acp is not None:
            yield from self._acp.complete_stream(request)
            return
        yield Thinking()
        turn = self._turn(request)
        try:
            while True:
                try:
                    delta = next(turn)
                except StopIteration as done:
                    yield StructuredDone(self._response(done.value))
                    return
                yield TextDelta(delta)
        except (PermanentError, TransientError) as error:
            yield StructuredDone(error=error)
        finally:
            turn.close()
