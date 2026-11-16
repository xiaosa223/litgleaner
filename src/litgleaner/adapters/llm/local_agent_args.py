import json
import os
import re
import shutil
import tomllib
from pathlib import Path

from litgleaner.adapters.llm.base import relax_schema
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.llm import LLMRequest, TextRequest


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


def build_args(
    executable: str,
    agent: str,
    directory: Path,
    request: LLMRequest | TextRequest,
    *,
    streaming: bool = False,
) -> list[str]:
    prefix = _launch_prefix(executable, agent)
    args = (
        _codex_args(prefix, directory, request)
        if agent == "codex"
        else _claude_args(prefix, request, streaming=streaming)
    )
    if request.model and request.model != "default":
        args.extend(["--model", request.model])
    if agent == "codex":
        args.append("-")
    return args


def _codex_args(prefix: list[str], directory: Path, request: LLMRequest | TextRequest) -> list[str]:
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
    if isinstance(request, LLMRequest):
        schema_path = directory / "schema.json"
        schema_path.write_text(json.dumps(relax_schema(request.schema)), encoding="utf-8")
        args.extend(["--output-schema", str(schema_path)])
    return args


def _claude_args(
    prefix: list[str],
    request: LLMRequest | TextRequest,
    *,
    streaming: bool,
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
    if streaming:
        args.extend(["--verbose", "--include-partial-messages"])
    if isinstance(request, LLMRequest):
        args.extend(["--json-schema", json.dumps(relax_schema(request.schema))])
    return args
