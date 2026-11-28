"""组装层的适配器参数和凭据检查；具体实现注册仍在 bootstrap。"""

import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from litgleaner.adapters.common.capture import configured_options
from litgleaner.adapters.fulltext.academic_browser import AcademicBrowserFullText
from litgleaner.adapters.llm.chatgpt_plan import ChatGPTPlanLLM
from litgleaner.adapters.llm.openai import DEFAULT_BASE_URL
from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.adapters.zotero.local_api import default_key_file, read_local_key, save_local_key
from litgleaner.adapters.zotero.writer_local import ZoteroLocalLibrary
from litgleaner.application.context import RuntimeSettings
from litgleaner.application.llm_gateway import Prompt
from litgleaner.domain.chunker import ChunkerConfig
from litgleaner.domain.embedding import EmbeddingSettings
from litgleaner.domain.errors import AuthFailed, ConfigError
from litgleaner.domain.hashing import stable_hash
from litgleaner.infra.academic_browser import LocalAcademicBrowser
from litgleaner.infra.browser_bridge import LocalBrowserBridge
from litgleaner.infra.chatgpt_oauth import TOKEN_URL, ChatGPTTokens
from litgleaner.infra.chatgpt_quota import ChatGPTQuota
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, AdapterConfig, LLMTask, LoadedConfig
from litgleaner.ports.browser_bridge import AcademicBrowser, BrowserBridge
from litgleaner.ports.fulltext import FullTextProvider
from litgleaner.ports.llm import LLM
from litgleaner.ports.secrets import SecretStore
from litgleaner.ports.source_capture import SourceRecipe

logger = logging.getLogger(__name__)
CONTACT_EMAIL = "LITGLEANER_CONTACT_EMAIL"


@dataclass(frozen=True)
class BuildArgs:
    name: str
    options: Mapping[str, Any]
    root: Path
    credentials: Mapping[str, str]

    optional: frozenset[str] = frozenset()
    secrets: SecretStore | None = None
    browser_bridge: BrowserBridge | None = None
    academic_browser: AcademicBrowser | None = None
    data_dir: Path | None = None
    seen: dict[str, bool] = field(default_factory=dict, repr=False, compare=False)
    contact_email: str | None = field(default_factory=lambda: os.environ.get(CONTACT_EMAIL) or None)

    def secret(self, env_name: str) -> str:
        """先读环境变量，再读系统钥匙串；配置文件里只写密钥名。"""
        if env_name not in self.credentials:
            raise ConfigError(f"{self.name} 需要在 credentials_env 中声明 {env_name}")
        value = (self.secrets or SystemSecretStore()).get(env_name) or ""
        self.seen[env_name] = bool(value)
        return value

    def optional_secret(self, env_name: str) -> str | None:
        """可选的 key 或联系邮箱：没有也能运行，只是额度更低。必须先在配置里声明。"""
        if env_name not in self.credentials and env_name not in self.optional:
            raise ConfigError(f"{self.name} 需要在 optional_env 中声明 {env_name}")
        value = (self.secrets or SystemSecretStore()).get(env_name) or None
        self.seen[env_name] = bool(value)
        return value

    def options_with_paths(self, *keys: str, commands: tuple[str, ...] = ()) -> dict[str, Any]:
        """把配置里的相对路径换成项目根目录下的绝对路径；命令只有写成路径时才换。"""
        resolved = dict(self.options)
        for key in keys:
            if key in resolved:
                resolved[key] = str(self.root / str(resolved[key]))
        for key in commands:
            command = str(resolved.get(key, ""))
            if "/" in command or "\\" in command:
                resolved[key] = str(self.root / command)
        return resolved

    @property
    def contact(self) -> str | None:
        """礼貌通道用的联系邮箱，所有来源共用，不是密钥，不需要逐个声明。"""
        return self.contact_email

    def path(self, option: str) -> Path:
        return self.root / str(self.options[option])

    def optional_path(self, option: str) -> Path | None:
        return self.path(option) if option in self.options else None


def source_recipe(source: object, adapter: str, args: BuildArgs) -> SourceRecipe:
    configured = configured_options(source)
    options, fields = configured or (dict(args.options), tuple(sorted(args.options)))
    return SourceRecipe(adapter, options, fields, dict(args.seen), args.contact)


def fulltext_bindings(
    entries: Iterable[AdapterConfig],
    build: Callable[[AdapterConfig], FullTextProvider],
    *,
    skip_unpaywall_without_email: bool = False,
) -> tuple[tuple[FullTextProvider, ...], FullTextProvider | None]:
    automatic: list[FullTextProvider] = []
    institutional = None
    dedicated = None
    for entry in entries:
        if not entry.enabled:
            continue
        try:
            provider = build(entry)
        except ConfigError as error:
            if can_skip_auto_zotero(entry, error) or (
                skip_unpaywall_without_email and can_skip_auto_unpaywall(entry, error)
            ):
                continue
            raise
        if entry.adapter == "instsci":
            if institutional is not None:
                raise ConfigError("机构下载仅支持一个 InstSci 会话配置")
            institutional = provider
        else:
            automatic.append(provider)
            if isinstance(provider, AcademicBrowserFullText):
                dedicated = provider
    return tuple(automatic), institutional or (dedicated.on_demand() if dedicated else None)


def configured_browser_bridge(
    config: LoadedConfig, bridge: BrowserBridge | None
) -> BrowserBridge | None:
    if bridge is None and any(
        entry.enabled and entry.adapter == "browser" for entry in config.app.fulltext
    ):
        return LocalBrowserBridge(config.database_path.parent)
    return bridge


def configured_academic_browser(
    config: LoadedConfig, browser: AcademicBrowser | None
) -> AcademicBrowser | None:
    if browser is None and any(
        entry.enabled and entry.adapter == "academic_browser" for entry in config.app.fulltext
    ):
        return LocalAcademicBrowser(config.database_path.parent)
    return browser


def pick[T](registry: Mapping[str, T], kind: str, name: str) -> T:
    if name not in registry:
        raise ConfigError(f"未知的{kind}适配器：{name}，可选：{sorted(registry)}")
    return registry[name]


def build_adapter[T](
    registry: Mapping[str, Callable[[BuildArgs], T]],
    kind: str,
    name: str,
    config: AdapterConfig,
    root: Path,
    *,
    secrets: SecretStore | None = None,
    recipes: dict[str, SourceRecipe] | None = None,
    browser_bridge: BrowserBridge | None = None,
    academic_browser: AcademicBrowser | None = None,
    data_dir: Path | None = None,
) -> T:
    factory = pick(registry, kind, config.adapter)
    credentials = {env: env for env in config.credentials_env}
    optional = frozenset(config.optional_env)
    args = BuildArgs(
        name,
        config.options,
        root,
        credentials,
        optional,
        secrets,
        browser_bridge,
        academic_browser,
        data_dir,
    )
    result = factory(args)
    if recipes is not None:
        recipes[name] = source_recipe(result, config.adapter, args)
    return result


def load_prompts(config: LoadedConfig) -> dict[str, Prompt]:
    directory = config.prompts_path
    names = {task.prompt for task in config.llm.tasks.values()}
    if config.llm.local_agents.selected is not None and "ask" not in config.llm.tasks:
        names.add("ask")
    prompts: dict[str, Prompt] = {}
    for name in names:
        path = directory / f"{name}.md"
        if not path.is_file():
            raise ConfigError(f"找不到提示词文件：{path}")
        prompts[name] = Prompt(name, path.read_text(encoding="utf-8"))
    return prompts


def _llm_key(args: BuildArgs) -> str | None:
    """credentials_env 写 0 个（本地服务）或 1 个变量名。声明了就必须有值，启动时报错。"""
    if len(args.credentials) > 1:
        raise ConfigError(f"大模型提供方 {args.name} 的 credentials_env 只能写一个变量")
    env = next(iter(args.credentials), None)
    if env is None:
        return None
    key = args.secret(env)
    if not key:
        raise ConfigError(f"大模型提供方 {args.name} 需要环境变量 {env}")
    return key


def chatgpt_plan(args: BuildArgs) -> ChatGPTPlanLLM:
    directory = args.data_dir or args.root / "data"
    tokens = ChatGPTTokens(args.secrets or SystemSecretStore(), args.options, directory=directory)
    base = args.options.get("base_url") or DEFAULT_BASE_URL
    if tokens.token_url == TOKEN_URL and (
        not isinstance(base, str) or base.rstrip("/") != DEFAULT_BASE_URL
    ):
        raise ConfigError("subscription_endpoint_invalid")
    quota = ChatGPTQuota(directory, args.name)
    return ChatGPTPlanLLM(args.name, args.options, tokens.access_token, quota.reserve)


def build_model_adapter(
    registry: Mapping[str, Callable[[BuildArgs], LLM]],
    config: LoadedConfig,
    name: str,
    secrets: SecretStore | None,
) -> LLM:
    return build_adapter(
        registry,
        "大模型",
        name,
        config.llm.providers[name],
        config.root,
        secrets=secrets,
        data_dir=config.database_path.parent,
    )


def llm_provider_version(task: LLMTask, provider: AdapterConfig) -> str:
    payload = {
        "name": task.provider,
        "adapter": provider.adapter,
        "options": dict(provider.options),
    }
    if task.reasoning_effort is not None:
        payload["reasoning_effort"] = task.reasoning_effort
    return stable_hash(payload)


def has_declared_llm_key(
    name: str, config: AdapterConfig, secrets: SecretStore | None = None
) -> bool:
    if config.adapter == CHATGPT_PLAN_PROTOCOL:
        try:
            return ChatGPTTokens(secrets or SystemSecretStore(), config.options).logged_in()
        except (AuthFailed, ConfigError):
            return False
    if not config.credentials_env or len(config.credentials_env) > 1:
        return True
    env = config.credentials_env[0]
    if (secrets or SystemSecretStore()).get(env):
        return True
    logger.warning("大模型提供方 %s 未配置密钥 %s，领读器暂不挂载对应任务路由", name, env)
    return False


def mount_llm(
    name: str, config: AdapterConfig, secrets: SecretStore | None, allow_missing: bool
) -> bool:
    return config.enabled and (
        not allow_missing
        or config.adapter == CHATGPT_PLAN_PROTOCOL
        or has_declared_llm_key(name, config, secrets)
    )


def _survey_sources_version(config: LoadedConfig) -> str:
    sources = {name: item.model_dump(mode="json") for name, item in config.sources.items()}
    fulltext = [item.model_dump(mode="json") for item in config.app.fulltext]
    return stable_hash((sources, fulltext, config.app.parser.model_dump(mode="json")))


def can_skip_auto_unpaywall(config: AdapterConfig, error: ConfigError) -> bool:
    if config.adapter == "unpaywall" and CONTACT_EMAIL in str(error):
        logger.warning("未配置 %s，已自动跳过 unpaywall", CONTACT_EMAIL)
        return True
    return False


def can_skip_auto_zotero(config: AdapterConfig, error: ConfigError) -> bool:
    if config.adapter != "zotero":
        return False
    if config.options.get("mode", "local") != "local" or "data_dir" in config.options:
        return False
    if "找不到 Zotero 数据目录" in str(error):
        logger.info("未检测到本机 Zotero 数据目录，已自动跳过 zotero")
        return True
    return False


def should_fallback_parser(config: AdapterConfig, secrets: SecretStore | None = None) -> bool:
    if config.adapter != "mineru_cloud":
        return False
    store = secrets or SystemSecretStore()
    if store.get("MINERU_API_TOKEN"):
        return False
    logger.warning("未配置 MINERU_API_TOKEN，已自动回退到本机解析器 pdf_text")
    return True


def _zotero_local(config: LoadedConfig) -> ZoteroLocalLibrary:
    library = config.app.library
    if library is None or library.adapter != "zotero_local":
        raise ConfigError("config/app.yaml 的 library 不是 zotero_local，见 docs/CHANNELS.md")
    return ZoteroLocalLibrary(
        library.options, api_key=read_local_key(os.environ, default_key_file())
    )


def authorize_zotero(config: LoadedConfig) -> Path:
    writer = _zotero_local(config)
    try:
        key = writer.authorize()
    finally:
        writer.close()
    path = default_key_file()
    save_local_key(key, path)
    return path


def zotero_status(config: LoadedConfig) -> list[str]:
    writer = _zotero_local(config)
    try:
        writer.probe()
        lines = ["Zotero 正在运行，本地 API 已开启"]
        key = read_local_key(os.environ, default_key_file())
        lines.append("已授权" if key else "未授权：运行 litgleaner zotero authorize")
        lines.append(f"目标分组：{writer.collection_name}（第一次写入时自动创建）")
        return lines
    finally:
        writer.close()


def local_agent_options(config: LoadedConfig) -> dict[str, Any]:
    prefs = config.llm.local_agents
    options: dict[str, Any] = {
        "agent": prefs.selected,
        "data_dir": str(config.database_path.parent),
    }
    if prefs.reasoning_effort is not None:
        options["reasoning_effort"] = prefs.reasoning_effort
    return options


def local_agent_version(config: LoadedConfig) -> str:
    prefs = config.llm.local_agents
    meta: dict[str, Any] = {"adapter": "local_agent", "agent": prefs.selected}
    if prefs.reasoning_effort is not None:
        meta["reasoning_effort"] = prefs.reasoning_effort
    return stable_hash(meta)


def runtime_settings(config: LoadedConfig) -> RuntimeSettings:
    chunker = config.app.chunker
    return RuntimeSettings(
        max_attempts=config.app.jobs.max_attempts,
        backoff_seconds=config.app.jobs.backoff_seconds,
        max_defer_hours=config.app.jobs.max_defer_hours,
        job_concurrency=config.app.jobs.concurrency,
        assess_token_budget=config.app.assess.token_budget,
        chunker=ChunkerConfig(chunker.target_tokens, chunker.max_tokens, chunker.overlap_sentences),
        timezone=config.timezone,
        ui_language=config.app.language.ui,
        reading_language=config.app.language.reading,
        survey=config.app.survey,
        survey_sources_version=_survey_sources_version(config),
        map=config.app.map,
        outline=config.app.outline,
        embedding=EmbeddingSettings.model_validate(
            config.memory.embedding.model_dump(include={"max_input_chars", "batch_size"})
        ),
        memory_policy=config.memory.candidates,
        relate=config.memory.relate,
    )
