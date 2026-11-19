import base64
import json
import os
import re
import shutil
import tomllib
from contextlib import suppress
from pathlib import Path
from typing import Literal

from litgleaner.adapters.llm.base import relax_schema, schema_instruction
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.llm import LLMImage, LLMRequest, TextRequest

AgentId = Literal["codex", "claude", "qoder"]

_CODEX_MODELS = (
    "gpt-5.4",
    "gpt-5.3-codex",
    "gpt-5.2-codex",
    "gpt-5.1-codex-max",
    "gpt-5.1-codex-mini",
    "o3",
    "o4-mini",
)
_CLAUDE_MODELS = (
    "claude-sonnet-4-6",
    "claude-opus-4-6",
    "claude-haiku-4-5",
    "sonnet",
    "opus",
    "haiku",
)
_EFFORTS = frozenset({"low", "medium", "high", "xhigh"})
_IMAGE_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def agent_defaults(agent: str) -> tuple[tuple[str, ...], str | None, str | None]:
    if agent == "codex":
        path = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "config.toml"
        config: dict[str, object] = {}
        with suppress(OSError, ValueError):
            if path.is_file():
                config = tomllib.loads(path.read_text(encoding="utf-8"))
        raw_model = config.get("model")
        default_model = (
            raw_model.strip()
            if isinstance(raw_model, str) and 0 < len(raw_model.strip()) <= 120
            else None
        )
        raw_effort = config.get("model_reasoning_effort")
        default_effort = (
            raw_effort if isinstance(raw_effort, str) and raw_effort in _EFFORTS else None
        )
        models = tuple(
            dict.fromkeys(([default_model] if default_model else []) + list(_CODEX_MODELS))
        )
        return models, default_model, default_effort
    if agent == "claude":
        return _CLAUDE_MODELS, None, None
    return (), None, None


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


_CODEX_OVERRIDES = (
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
)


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
    overrides = list(_CODEX_OVERRIDES)
    # CLI -c 的 key 按点分割，并非完整 TOML key 解析；引号会变成名字的一部分。
    # 无法安全逐项覆盖的名字必须拒绝，不能漏掉该 MCP 再继续请求。
    if any(not isinstance(name, str) or not re.fullmatch(r"[\w-]+", name) for name in names):
        raise PermanentError("Codex 的 MCP 名称包含特殊字符，请改用 API 或调整名称后重试")
    overrides.extend(f"mcp_servers.{name}.enabled=false" for name in sorted(names))
    return [value for override in overrides for value in ("-c", override)]


def _write_images(directory: Path, images: tuple[LLMImage, ...]) -> list[Path]:
    paths: list[Path] = []
    for index, image in enumerate(images):
        ext = _IMAGE_EXT.get(image.media_type, ".png")
        target = directory / f"attachment-{index}{ext}"
        try:
            target.write_bytes(base64.b64decode(image.data_base64, validate=True))
        except (ValueError, OSError):
            raise PermanentError("附件图片格式无效，请重新选择图片后重试") from None
        paths.append(target)
    return paths


def build_args(
    executable: str,
    agent: AgentId,
    directory: Path,
    request: LLMRequest | TextRequest,
    *,
    streaming: bool = False,
    reasoning_effort: str | None = None,
) -> list[str]:
    prefix = _launch_prefix(executable, agent)
    if agent == "qoder":
        return _qoder_args(
            prefix, directory, request, streaming=streaming, reasoning_effort=reasoning_effort
        )
    if agent == "codex":
        args = _codex_args(prefix, directory, request, reasoning_effort=reasoning_effort)
    else:
        args = _claude_args(
            prefix, directory, request, streaming=streaming, reasoning_effort=reasoning_effort
        )
    if request.model and request.model != "default":
        args.extend(["--model", request.model])
    if agent == "codex":
        args.append("-")
    return args


def _codex_args(
    prefix: list[str],
    directory: Path,
    request: LLMRequest | TextRequest,
    *,
    reasoning_effort: str | None = None,
) -> list[str]:
    system_path = directory / "instructions.txt"
    system_path.write_text(request.system, encoding="utf-8")
    args = [
        *prefix,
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
    if reasoning_effort in _EFFORTS:
        args.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
    if isinstance(request, LLMRequest):
        for image_path in _write_images(directory, request.images):
            args.extend(["-i", str(image_path)])
        schema_path = directory / "schema.json"
        schema_path.write_text(
            json.dumps(_codex_schema(relax_schema(request.schema))), encoding="utf-8"
        )
        args.extend(["--output-schema", str(schema_path)])
    return args


def _codex_schema(node: object) -> object:
    if isinstance(node, list):
        return [_codex_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: _codex_schema(value) for key, value in node.items() if key != "uniqueItems"}
    if isinstance(properties := node.get("properties"), dict):
        result["properties"] = {name: _codex_schema(value) for name, value in properties.items()}
        result["required"] = list(properties)
        result["additionalProperties"] = False
    return result


def _claude_args(
    prefix: list[str],
    directory: Path,
    request: LLMRequest | TextRequest,
    *,
    streaming: bool,
    reasoning_effort: str | None = None,
) -> list[str]:
    args = [
        *prefix,
        "--print",
        "--output-format",
        "stream-json" if streaming else "json",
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
    if reasoning_effort in _EFFORTS:
        args.extend(["--effort", "max" if reasoning_effort == "xhigh" else reasoning_effort])
    if streaming:
        args.extend(["--verbose", "--include-partial-messages"])
    if isinstance(request, LLMRequest):
        _write_images(directory, request.images)
        args.extend(["--json-schema", json.dumps(relax_schema(request.schema))])
    return args


def _qoder_args(
    prefix: list[str],
    directory: Path,
    request: LLMRequest | TextRequest,
    *,
    streaming: bool,
    reasoning_effort: str | None,
) -> list[str]:
    system = request.system
    args = [
        *prefix,
        "--print",
        "--output-format",
        "stream-json",
        "--tools",
        "",
        "--disallowed-tools",
        "mcp_call,mcp_get,mcp_list",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--setting-sources",
        "",
        "--settings",
        '{"disableAllHooks":true}',
        "--disable-builtin-skills",
        "--permission-mode",
        "dont_ask",
        "--no-session-persistence",
    ]
    if streaming:
        args.append("--include-partial-messages")
    if request.model and request.model != "default":
        args.append(f"--model={request.model}")
    if reasoning_effort in _EFFORTS:
        args.extend(["--reasoning-effort", reasoning_effort])
    if isinstance(request, LLMRequest):
        system += schema_instruction(request.schema)
        for image_path in _write_images(directory, request.images):
            args.extend(["--attachment", str(image_path)])
    return [*args, "--system-prompt", system]
