"""配置加载和校验。错误在启动时一次报清楚，并指出是哪个文件。"""

import locale
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.embedding import EmbeddingSettings
from litgleaner.domain.errors import ConfigError
from litgleaner.domain.glossary import Glossary
from litgleaner.domain.language import UILanguageCode, normalize_language_tag
from litgleaner.domain.memory_policy import MemoryPolicy
from litgleaner.domain.outline import TopicOutlineSettings
from litgleaner.domain.relate_settings import RelateSettings
from litgleaner.domain.retention import RetentionPolicy
from litgleaner.domain.routing import ALL_TOPICS, PUBLIC_TOPICS, Route
from litgleaner.domain.rubric import Rubric
from litgleaner.domain.survey import SurveySettings
from litgleaner.domain.topic import Topic
from litgleaner.domain.topic_map import TopicMapSettings
from litgleaner.domain.venues import VenueCatalog
from litgleaner.infra.config_files import load_config_file
from litgleaner.infra.config_overlay import load_layered_model
from litgleaner.infra.journal_sets import build_venue_catalog, load_journal_sets
from litgleaner.infra.read_settings import ReadSettings, load_timezone
from litgleaner.ports.model_settings import USER_INITIATED_TASKS, ModelTask

BASE_CONFIG_FILES = ("llm.yaml", "sources.yaml")
CHATGPT_PLAN_PROTOCOL = "openai_chatgpt_plan"


class AdapterConfig(FrozenModel):
    adapter: str
    enabled: bool = True
    credentials_env: tuple[str, ...] = ()
    optional_env: tuple[str, ...] = ()
    options: Mapping[str, Any] = Field(default_factory=dict)


class EmbeddingConfig(EmbeddingSettings):
    max_input_chars: int = Field(default=8000, ge=100, le=100000, strict=True)
    batch_size: int = Field(default=16, ge=1, le=256, strict=True)
    adapter: str = Field(default="fastembed", min_length=1, max_length=100)
    enabled: bool = Field(default=True, strict=True)
    model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        min_length=1,
        max_length=300,
    )
    dimensions: int = Field(default=384, ge=1, le=65536, strict=True)
    cache_dir: str | None = Field(default=None, min_length=1)
    threads: int = Field(default=1, ge=1, le=64, strict=True)

    @field_validator("adapter", "model", "cache_dir")
    @classmethod
    def _nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("不能只包含空白")
        return value.strip() if value is not None else value


class MemoryConfig(FrozenModel):
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    candidates: MemoryPolicy = Field(default_factory=MemoryPolicy)
    relate: RelateSettings = Field(default_factory=RelateSettings)


class ChannelConfig(AdapterConfig):
    renderer: str
    visibility: Literal["private", "public"]


class JobSettings(FrozenModel):
    max_attempts: int = Field(default=3, ge=1)
    backoff_seconds: int = Field(default=300, ge=0)
    max_defer_hours: int = Field(default=48, gt=0)
    concurrency: int = Field(default=4, ge=1, le=16)


class ChunkerSettings(FrozenModel):
    target_tokens: int = Field(default=800, gt=0)
    max_tokens: int = Field(default=1200, gt=0)
    overlap_sentences: int = Field(default=1, ge=0)


class AssessSettings(FrozenModel):
    token_budget: int = Field(default=6000, gt=0)


class BackupSettings(FrozenModel):
    dir: str | None = None  # 不写时放在数据库所在目录的 backups/ 下
    keep: int = Field(default=14, ge=1)


def _system_language() -> UILanguageCode:
    try:
        name = locale.getlocale()[0]
    except (ValueError, TypeError, locale.Error):
        return "zh-CN"  # 系统 locale 损坏时按首发语言回退，不阻止启动
    return "zh-CN" if (name or "").lower().startswith("zh") else "en"


class LanguageSettings(FrozenModel):
    ui: UILanguageCode = Field(default_factory=_system_language)
    reading: str = "zh-CN"

    @field_validator("reading")
    @classmethod
    def _reading_tag(cls, value: str) -> str:
        return normalize_language_tag(value)

    @model_validator(mode="before")
    @classmethod
    def _follow_ui(cls, value: object) -> object:
        if not isinstance(value, Mapping):
            return value
        settings = dict(value)
        if "ui" not in settings:
            settings["ui"] = _system_language()
        if "reading" not in settings:
            settings["reading"] = settings["ui"]
        return settings


class AppSettings(FrozenModel):
    database: str
    blob_root: str
    archive_dir: str
    prompts_dir: str
    timezone: str
    language: LanguageSettings = Field(default_factory=LanguageSettings)
    jobs: JobSettings = JobSettings()
    chunker: ChunkerSettings = ChunkerSettings()
    assess: AssessSettings = AssessSettings()
    backup: BackupSettings = BackupSettings()
    fulltext: tuple[AdapterConfig, ...] = ()
    parser: AdapterConfig = AdapterConfig(adapter="pdf_text")
    library: AdapterConfig | None = None  # 加入文献库，不写或 enabled: false 时关闭
    venues: AdapterConfig | None = None
    survey: SurveySettings = Field(default_factory=SurveySettings)
    map: TopicMapSettings = Field(default_factory=TopicMapSettings)
    outline: TopicOutlineSettings = Field(default_factory=TopicOutlineSettings)


class SourcesFile(FrozenModel):
    sources: Mapping[str, AdapterConfig]


class ChannelsFile(FrozenModel):
    channels: Mapping[str, ChannelConfig]
    routes: tuple[Route, ...] = ()


ReasoningEffort = Literal["low", "medium", "high", "xhigh"]


class LLMTask(FrozenModel):
    provider: str
    model: str
    prompt: str
    daily_budget_usd: float | None = Field(default=None, ge=0, strict=True, allow_inf_nan=False)
    reasoning_effort: ReasoningEffort | None = None


class LLMBudget(FrozenModel):
    daily_usd: float = Field(ge=0)
    # 价格未知的模型每日 token 上限（输入加输出，ADR 0013）；0 表示禁止调用
    daily_tokens_unpriced: int = Field(default=2_000_000, ge=0, strict=True)


class LocalAgentPreferences(FrozenModel):
    selected: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,47}$")
    disabled: tuple[str, ...] = ()
    model: str | None = Field(
        default=None, min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9._:/-]+$"
    )
    reasoning_effort: ReasoningEffort | None = None

    @model_validator(mode="after")
    def _selection_enabled(self) -> "LocalAgentPreferences":
        if self.selected is not None and self.selected in self.disabled:
            raise ValueError("selected_agent_disabled")
        return self


class FavoriteModel(FrozenModel):
    source: str = Field(pattern=r"^(agent|api):[A-Za-z0-9_.-]{1,64}$")
    model: str = Field(min_length=1, max_length=200)


class LLMFile(FrozenModel):
    providers: Mapping[str, AdapterConfig] = Field(default_factory=dict)
    tasks: Mapping[ModelTask, LLMTask] = Field(default_factory=dict)
    budget: LLMBudget = LLMBudget(daily_usd=2)
    local_agents: LocalAgentPreferences = Field(default_factory=LocalAgentPreferences)
    favorite_models: tuple[FavoriteModel, ...] = Field(default=(), max_length=50)

    @model_validator(mode="after")
    def _subscription_tasks(self) -> "LLMFile":
        for name, task in self.tasks.items():
            provider = self.providers.get(task.provider)
            if (
                provider
                and provider.adapter == CHATGPT_PLAN_PROTOCOL
                and name not in USER_INITIATED_TASKS
            ):
                raise ValueError("subscription_background_task_unsupported")
        return self

    @field_validator("favorite_models")
    @classmethod
    def _unique_favorites(cls, favorites: tuple[FavoriteModel, ...]) -> tuple[FavoriteModel, ...]:
        if len({(item.source, item.model) for item in favorites}) != len(favorites):
            raise ValueError("answerer_favorites_invalid")
        return favorites


@dataclass(frozen=True)
class LoadedConfig:
    root: Path
    app: AppSettings
    sources: Mapping[str, AdapterConfig]
    channels: Mapping[str, ChannelConfig]
    routes: tuple[Route, ...]
    llm: LLMFile
    topics: Mapping[str, Topic]
    rubrics: Mapping[str, Rubric]
    journal_sets: Mapping[str, tuple[str, ...]]
    timezone: ZoneInfo
    glossaries: Mapping[str, Glossary] = field(default_factory=dict)
    config_dir: Path | None = None
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    venue_catalog: VenueCatalog = field(default_factory=VenueCatalog)
    bundle_dir: Path | None = None
    retention: RetentionPolicy = field(default_factory=RetentionPolicy)

    @property
    def settings_dir(self) -> Path:
        return self.config_dir or self.root / "config"

    @property
    def base_dir(self) -> Path:
        return self.bundle_dir / "config" if self.bundle_dir is not None else self.settings_dir

    @property
    def prompts_path(self) -> Path:
        return (self.bundle_dir or self.root) / self.app.prompts_dir

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.root / self.app.database}"

    def path(self, relative: str) -> Path:
        return self.root / relative

    @property
    def database_path(self) -> Path:
        return self.path(self.app.database)

    @property
    def backup_dir(self) -> Path:
        if self.app.backup.dir:
            return self.path(self.app.backup.dir)
        return self.database_path.parent / "backups"

    @property
    def embedding_cache_dir(self) -> Path:
        configured = self.memory.embedding.cache_dir
        return (
            self.path(configured) if configured else self.database_path.parent / "models/embeddings"
        )


# 同目录下的术语表和检索式草稿不是主题文件
_NOT_TOPICS = (".glossary.yaml", ".draft.yaml")


def _load_topics(directory: Path) -> dict[str, Topic]:
    topics: dict[str, Topic] = {}
    for path in sorted(directory.glob("*.yaml")):
        if path.name.endswith(_NOT_TOPICS):
            continue
        topic = load_config_file(path, Topic)
        if topic.id != path.stem:
            raise ConfigError(f"主题文件 {path} 的 id 必须和文件名一致，当前为 {topic.id}")
        topics[topic.id] = topic
    return topics


def _load_glossaries(directory: Path, topics: Mapping[str, Topic]) -> dict[str, Glossary]:
    """config/topics/<topic-id>.glossary.yaml，可以没有（视为空表）。"""
    glossaries: dict[str, Glossary] = {}
    for path in sorted(directory.glob("*.glossary.yaml")):
        topic_id = path.name.removesuffix(".glossary.yaml")
        if topic_id not in topics:
            raise ConfigError(f"术语表 {path} 对应的主题 {topic_id} 不存在")
        glossaries[topic_id] = load_config_file(path, Glossary)
    return glossaries


def _load_rubrics(directory: Path) -> dict[str, Rubric]:
    rubrics: dict[str, Rubric] = {}
    for path in sorted(directory.glob("*.json")):
        rubric = load_config_file(path, Rubric)
        if rubric.id != path.stem:
            raise ConfigError(f"指标文件 {path} 的 id 必须和文件名一致，当前为 {rubric.id}")
        rubrics[rubric.id] = rubric
    return rubrics


def _check_topics(
    topics: Mapping[str, Topic],
    rubrics: Mapping[str, Rubric],
    journals: Mapping[str, tuple[str, ...]],
) -> None:
    for topic in topics.values():
        if topic.rubric not in rubrics:
            raise ConfigError(f"主题 {topic.id} 引用了不存在的指标：{topic.rubric}")
        for name in topic.journal_sets:
            if name not in journals:
                raise ConfigError(f"主题 {topic.id} 引用了不存在的期刊清单：{name}")


def _check_routes(
    file: ChannelsFile, topics: Mapping[str, Topic], rubrics: Mapping[str, Rubric]
) -> None:
    tiers = {tier.key for rubric in rubrics.values() for tier in rubric.tiers}
    tiers |= {rubric.provisional.tier for rubric in rubrics.values()}
    for route in file.routes:
        if route.channel not in file.channels:
            raise ConfigError(f"路由 {route.id} 引用了不存在的渠道：{route.channel}")
        if unknown := set(route.tiers) - tiers:
            raise ConfigError(f"路由 {route.id} 引用了不存在的等级：{sorted(unknown)}")
        if route.topic not in {ALL_TOPICS, PUBLIC_TOPICS, *topics}:
            raise ConfigError(f"路由 {route.id} 引用了不存在的主题：{route.topic}")
    ids = [route.id for route in file.routes]
    if len(ids) != len(set(ids)):
        raise ConfigError("路由 id 不能重复")


def load_read_settings(config_dir: Path) -> ReadSettings:
    directory = config_dir.resolve()
    app = load_layered_model(directory, "app", AppSettings, base_dir=directory)
    topics = _load_topics(directory / "topics")
    rubrics = _load_rubrics(directory / "rubrics")
    journal_files = load_journal_sets(directory / "journals")
    journals = {name: journal.issns for name, journal in journal_files.items()}
    _check_topics(topics, rubrics, journals)
    return ReadSettings(
        directory,
        app,
        topics,
        rubrics,
        build_venue_catalog(journal_files),
        load_timezone(app.timezone),
        journals,
        lambda: load_layered_model(directory, "retention", RetentionPolicy),
    )


def load_config(config_dir: Path, *, bundle_dir: Path | None = None) -> LoadedConfig:
    directory = config_dir.resolve()
    bundle = bundle_dir.resolve() if bundle_dir is not None else None
    base_dir = bundle / "config" if bundle is not None else directory
    if bundle is not None and (
        stale := [name for name in BASE_CONFIG_FILES if (directory / name).exists()]
    ):
        raise ConfigError(
            f"配置目录 {directory} 中存在旧基底副本：{', '.join(stale)}，请删除这些文件；"
            "界面设置保存在 *.local.yaml 中，不受影响"
        )
    settings = load_read_settings(directory)
    channels = load_config_file(directory / "channels.yaml", ChannelsFile)
    _check_routes(channels, settings.topics, settings.rubrics)
    return LoadedConfig(
        root=settings.root,
        app=settings.app,
        sources=load_layered_model(directory, "sources", SourcesFile, base_dir=base_dir).sources,
        channels=channels.channels,
        routes=channels.routes,
        llm=load_layered_model(directory, "llm", LLMFile, base_dir=base_dir),
        topics=settings.topics,
        rubrics=settings.rubrics,
        journal_sets=settings.journal_sets,
        venue_catalog=settings.venue_catalog,
        timezone=settings.timezone,
        glossaries=_load_glossaries(directory / "topics", settings.topics),
        config_dir=directory,
        memory=load_config_file(directory / "memory.yaml", MemoryConfig)
        if (directory / "memory.yaml").exists()
        else MemoryConfig(),
        bundle_dir=bundle,
        retention=load_layered_model(directory, "retention", RetentionPolicy, base_dir=base_dir),
    )
