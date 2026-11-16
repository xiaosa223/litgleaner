"""本机 CLI 发现与仅供论文问答的无工具调用；不安装、不登录、不恢复其他会话。"""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import tomllib
from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from litgleaner.adapters.common.options import parse_options
from litgleaner.adapters.llm.base import parse_json_object, relax_schema
from litgleaner.domain.base import FrozenModel
from litgleaner.domain.chunker import estimate_tokens
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.llm import (
    LLMRequest,
    LLMResponse,
    StreamDone,
    StreamEvent,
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


_PRESETS = (
    ("claude", "Claude", "claude"),
    ("codex", "Codex", "codex"),
    ("pi", "Pi", "pi"),
    ("antigravity", "Antigravity", "antigravity"),
    ("hermes", "Hermes", "hermes"),
)
_SUPPORTED = frozenset({"claude", "codex"})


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
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
    return None


def _launch_prefix(executable: str, agent: str) -> list[str]:
    """npm 的 Windows .cmd 不能承载含论文的参数，直接启动对应 Node 入口。"""
    if Path(executable).suffix.casefold() not in {".cmd", ".bat"}:
        return [executable]
    packages = {
        "codex": "@openai/codex/bin/codex.js",
        "claude": "@anthropic-ai/claude-code/cli.js",
    }
    package = packages.get(agent)
    node = shutil.which("node")
    script = Path(executable).parent / "node_modules" / package if package else None
    if node and script is not None and script.is_file():
        return [node, str(script)]
    raise PermanentError("无法安全启动此 Agent 包装器，请安装原生 CLI 后重新检测")


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    else:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)


def _run(
    args: list[str],
    *,
    cwd: Path,
    text: str = "",
    timeout: float = 180,
    limit: int = 2_000_000,
    active: set[subprocess.Popen[bytes]] | None = None,
    lock: threading.Lock | None = None,
) -> tuple[int, str, str]:
    """并行排空两个管道、限制字节数，超时和取消都终止整个子进程组。"""
    env = dict(os.environ)
    # 从领读器创建独立调用，避免继承宿主 Claude 会话的嵌套会话标识。
    env.pop("CLAUDECODE", None)
    kwargs: dict[str, Any] = (
        {"creationflags": 0x00000200}  # CREATE_NEW_PROCESS_GROUP（跨平台类型检查）
        if os.name == "nt"
        else {"start_new_session": True}
    )
    process = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kwargs,
    )
    if active is not None and lock is not None:
        with lock:
            active.add(process)
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()

    def read(pipe: Any, buffer: bytearray) -> None:
        try:
            while chunk := pipe.read(8192):
                if len(buffer) + len(chunk) > limit:
                    overflow.set()
                    _kill_tree(process)
                    return
                buffer.extend(chunk)
        finally:
            pipe.close()

    def write() -> None:
        assert process.stdin is not None
        try:
            process.stdin.write(text.encode("utf-8"))
            process.stdin.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            process.stdin.close()

    workers = [
        threading.Thread(target=read, args=(process.stdout, buffers[0]), daemon=True),
        threading.Thread(target=read, args=(process.stderr, buffers[1]), daemon=True),
        threading.Thread(target=write, daemon=True),
    ]
    for worker in workers:
        worker.start()
    try:
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise TransientError("Agent 回答超时，请稍后重试或切换模型") from None
    finally:
        # 即使父进程已结束，也清理可能继承管道的子进程。
        _kill_tree(process)
        process.wait(timeout=5)
        for worker in workers:
            worker.join(timeout=5)
        if active is not None and lock is not None:
            with lock:
                active.discard(process)
    if overflow.is_set():
        raise PermanentError("Agent 输出超过限制，请缩小问题后重试")
    return (
        process.returncode,
        bytes(buffers[0]).decode("utf-8", "replace"),
        bytes(buffers[1]).decode("utf-8", "replace"),
    )


def discover_agents() -> tuple[LocalAgentInfo, ...]:
    """仅探测可执行程序和版本；已安装不代表已登录或模型可用。"""
    result = []
    for id_, name, command in _PRESETS:
        executable = _executable(command)
        version = None
        desktop_installed = False
        # Antigravity 的桌面安装不一定提供 PATH 命令，不能误报“未安装”。
        if id_ == "antigravity":
            bundles = (
                Path("/Applications/Antigravity.app"),
                Path.home() / "Applications/Antigravity.app",
            )
            for bundle in bundles:
                if bundle.is_dir():
                    desktop_installed = True
                    with suppress(OSError, ValueError, plistlib.InvalidFileException):
                        info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
                        raw_version = (
                            info.get("CFBundleShortVersionString")
                            if isinstance(info, dict)
                            else None
                        )
                        if isinstance(raw_version, str):
                            version = raw_version[:160]
                    break
            if os.name == "nt":
                local = os.environ.get("LOCALAPPDATA")
                desktop_installed |= bool(
                    local and (Path(local) / "Programs/Antigravity/Antigravity.exe").is_file()
                )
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
        result.append(
            LocalAgentInfo(
                id_,
                name,
                bool(executable) or desktop_installed,
                executable,
                version,
                supported,
                detail,
            )
        )
    return tuple(result)


class LocalAgentOptions(FrozenModel):
    agent: Literal["codex", "claude"]
    timeout_seconds: float = Field(default=180, gt=0, le=1800)
    max_output_bytes: int = Field(default=2_000_000, ge=4096, le=10_000_000)


def _codex_config_overrides() -> list[str]:
    """保留用户模型/登录配置，逐项禁用用户和 profile 中的 MCP。"""
    path = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "config.toml"
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        raise PermanentError("无法读取 Codex 配置，请先在终端确认 Codex 可以启动") from None
    names = set(config.get("mcp_servers", {}))
    for profile in config.get("profiles", {}).values():
        if isinstance(profile, dict):
            names.update(profile.get("mcp_servers", {}))
    overrides = [
        'approval_policy="never"',
        'web_search="disabled"',
        "project_doc_max_bytes=0",
        "notify=[]",
        'history.persistence="none"',
        "skills.include_instructions=false",
        "features.shell_tool=false",
        "features.shell_snapshot=false",
        "features.unified_exec=false",
        "features.hooks=false",
        "features.codex_hooks=false",
        "features.apps=false",
        "features.plugins=false",
        "features.remote_plugin=false",
        "features.memories=false",
        "features.multi_agent=false",
        "features.view_image=false",
        "features.browser_use=false",
        "features.browser_use_external=false",
        "features.browser_use_full_cdp_access=false",
        "features.computer_use=false",
        "features.code_mode=false",
        "features.code_mode_host=false",
        "features.code_mode_host_grpc=false",
        "features.multi_agent_v2=false",
        "features.image_generation=false",
        "features.goals=false",
        "features.skill_search=false",
        "features.skill_mcp_dependency_install=false",
        "features.workspace_dependencies=false",
    ]
    # CLI -c 的 key 按点分割，并非完整 TOML key 解析；引号会变成名字的一部分。
    # 无法安全逐项覆盖的名字必须拒绝，不能漏掉该 MCP 再继续请求。
    if any(not isinstance(name, str) or not re.fullmatch(r"[\w-]+", name) for name in names):
        raise PermanentError("Codex 的 MCP 名称包含特殊字符，请改用 API 或调整名称后重试")
    overrides.extend(f"mcp_servers.{name}.enabled=false" for name in sorted(names))
    return [value for override in overrides for value in ("-c", override)]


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
        data = json.loads(output)
        if not isinstance(data, dict) or data.get("is_error"):
            raise ValueError
        structured = data.get("structured_output")
        text = (
            json.dumps(structured, ensure_ascii=False) if structured is not None else data["result"]
        )
        if not isinstance(text, str):
            raise ValueError
        usage = data.get("usage") or {}
        models = data.get("modelUsage") or {}
        model = next(iter(models), request.model)
        return _Reply(
            text,
            f"local:claude/{model}",
            _usage(usage.get("input_tokens"), estimate_tokens(request.system + request.user))
            + _usage(usage.get("cache_read_input_tokens"), 0)
            + _usage(usage.get("cache_creation_input_tokens"), 0),
            _usage(usage.get("output_tokens"), estimate_tokens(text)),
        )
    except (KeyError, ValueError, TypeError, AttributeError):
        raise TransientError("Claude 没有返回完整回答，请确认登录状态后重试") from None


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

    def _reply(self, request: LLMRequest | TextRequest) -> _Reply:
        if request.task != "ask":
            raise PermanentError("本机 Agent 只用于论文问答")
        agent = self._options.agent
        executable = _executable(agent)
        if executable is None:
            raise PermanentError("没有找到本机 Agent，请安装后重新检测，或切换为 API 模型")
        with tempfile.TemporaryDirectory(prefix="litgleaner-agent-") as temporary:
            directory = Path(temporary)
            if agent == "codex":
                system_path = directory / "instructions.txt"
                system_path.write_text(request.system, encoding="utf-8")
                args = [
                    *_launch_prefix(executable, agent),
                    "exec",
                    "--skip-git-repo-check",
                    "--ephemeral",
                    "--json",
                    "--sandbox",
                    "read-only",
                    "--color",
                    "never",
                    "--ignore-rules",
                    *_codex_config_overrides(),
                    "-c",
                    f"model_instructions_file={json.dumps(str(system_path))}",
                ]
                if isinstance(request, LLMRequest):
                    schema_path = directory / "schema.json"
                    schema_path.write_text(
                        json.dumps(relax_schema(request.schema)), encoding="utf-8"
                    )
                    args.extend(["--output-schema", str(schema_path)])
            else:
                args = [
                    *_launch_prefix(executable, agent),
                    "--print",
                    "--output-format",
                    "json",
                    "--tools",
                    "",
                    "--strict-mcp-config",
                    "--mcp-config",
                    '{"mcpServers":{}}',
                    "--disable-slash-commands",
                    "--no-session-persistence",
                    "--permission-mode",
                    "plan",
                    "--settings",
                    '{"disableAllHooks":true}',
                    "--system-prompt",
                    request.system,
                ]
                if isinstance(request, LLMRequest):
                    args.extend(["--json-schema", json.dumps(relax_schema(request.schema))])
            if request.model and request.model != "default":
                args.extend(["--model", request.model])
            if agent == "codex":
                args.append("-")
            try:
                code, output, _ = _run(
                    args,
                    cwd=directory,
                    text=request.user,
                    timeout=self._options.timeout_seconds,
                    limit=self._options.max_output_bytes,
                    active=self._active,
                    lock=self._lock,
                )
            except OSError:
                raise PermanentError("无法启动本机 Agent，请在终端检查安装后重新检测") from None
            if code != 0:
                # CLI stderr 可能含认证头、完整提示词或用户路径，不回显到日志/界面。
                raise PermanentError("Agent 连接失败，请在终端检查登录和模型设置后重试")
            return (
                _codex_reply(output, request)
                if agent == "codex"
                else _claude_reply(output, request)
            )

    def complete(self, request: LLMRequest) -> LLMResponse:
        reply = self._reply(request)
        return LLMResponse(
            parse_json_object(reply.text, self.name),
            reply.model,
            reply.input_tokens,
            reply.output_tokens,
            None,
        )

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
