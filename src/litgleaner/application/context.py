"""运行时依赖。所有阶段都通过它拿到接口，不直接构造任何实现。"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from litgleaner.application.activity import ActivityBoard
from litgleaner.application.llm_gateway import LLMGateway
from litgleaner.application.qa_live import QALive
from litgleaner.application.venue_board import VenueSyncBoard
from litgleaner.domain.chunker import ChunkerConfig
from litgleaner.domain.embedding import EmbeddingSettings
from litgleaner.domain.glossary import Glossary
from litgleaner.domain.identity import Alias
from litgleaner.domain.language import LanguageCode, UILanguageCode
from litgleaner.domain.memory_policy import MemoryPolicy
from litgleaner.domain.outline import TopicOutlineSettings
from litgleaner.domain.relate_settings import RelateSettings
from litgleaner.domain.routing import Route
from litgleaner.domain.rubric import Rubric
from litgleaner.domain.survey import SurveySettings
from litgleaner.domain.topic import Topic
from litgleaner.domain.topic_map import TopicMapSettings
from litgleaner.domain.venues import VenueCatalog
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.browser_bridge import AcademicBrowser, BrowserBridge
from litgleaner.ports.document_text import DocumentText
from litgleaner.ports.embedder import Embedder
from litgleaner.ports.extensions import LocalSettings
from litgleaner.ports.fulltext import FullTextProvider, StructuredFormat
from litgleaner.ports.images import AnimationEncoder, ImageGenerator
from litgleaner.ports.library import ReferenceLibrary
from litgleaner.ports.parser import Parser, StructuredParser
from litgleaner.ports.publisher import Publisher, Renderer
from litgleaner.ports.seed_library import SeedCollectionReader
from litgleaner.ports.source import Source
from litgleaner.ports.source_capture import SourceCapture
from litgleaner.ports.store import Store
from litgleaner.ports.topic_draft import TopicDraftStore
from litgleaner.ports.venues import VenueDirectory


@dataclass(frozen=True)
class ChannelBinding:
    name: str
    visibility: str
    renderer: Renderer
    publisher: Publisher


@dataclass(frozen=True)
class RuntimeSettings:
    max_attempts: int
    backoff_seconds: int
    max_defer_hours: int
    assess_token_budget: int
    chunker: ChunkerConfig
    timezone: ZoneInfo
    ui_language: UILanguageCode = "zh-CN"
    reading_language: LanguageCode = "zh-CN"
    survey: SurveySettings = field(default_factory=SurveySettings)
    survey_sources_version: str = ""
    map: TopicMapSettings = field(default_factory=TopicMapSettings)
    outline: TopicOutlineSettings = field(default_factory=TopicOutlineSettings)
    embedding: EmbeddingSettings = field(default_factory=EmbeddingSettings)
    memory_policy: MemoryPolicy = field(default_factory=MemoryPolicy)
    relate: RelateSettings = field(default_factory=RelateSettings)
    job_concurrency: int = 1


@dataclass(frozen=True)
class AppContext:
    store: Store
    sources: Mapping[str, Source]
    fulltext: tuple[FullTextProvider, ...]
    parser: Parser
    llm: LLMGateway
    channels: Mapping[str, ChannelBinding]
    blobs: BlobStore
    archive: BlobStore
    clock: Callable[[], datetime]
    settings: RuntimeSettings
    topics: Mapping[str, Topic]
    glossaries: Mapping[str, Glossary]
    journal_sets: Mapping[str, tuple[str, ...]]
    rubrics: Mapping[str, Rubric]
    routes: tuple[Route, ...]
    institutional_fulltext: FullTextProvider | None = None
    browser_bridge: BrowserBridge | None = None
    academic_browser: AcademicBrowser | None = None
    library: ReferenceLibrary | None = None
    local_settings: LocalSettings | None = None
    images: ImageGenerator | None = None
    animation_encoder: AnimationEncoder | None = None
    seed_reader: SeedCollectionReader | None = None
    embedder: Embedder | None = None
    documents: DocumentText | None = None  # 上传文档的文字抽取（ADR 0012）
    source_capture: SourceCapture | None = None
    topic_drafts: TopicDraftStore | None = None  # 检索式草稿写在主题文件旁边（第 7.2 节）

    activity: ActivityBoard = field(default_factory=ActivityBoard)
    qa_live: QALive = field(default_factory=QALive)
    structured_parsers: Mapping[StructuredFormat, StructuredParser] = field(default_factory=dict)

    venue_catalog: VenueCatalog = field(default_factory=VenueCatalog)
    venue_directory: VenueDirectory | None = None
    venue_sync: VenueSyncBoard = field(default_factory=VenueSyncBoard)
    preprint_alias: Callable[[Alias], bool] = field(
        default=lambda alias: alias.scheme == "preprint"
    )

    def rubric_policy_hash(self, rubric: Rubric) -> str:
        return rubric.effective_policy_hash(self.venue_catalog.catalog_hash)

    def today(self) -> date:
        return self.clock().astimezone(self.settings.timezone).date()

    def now_iso(self) -> str:
        return self.clock().isoformat()

    def close(self) -> None:
        try:
            if self.images is not None:
                self.images.close()
        finally:
            self.blobs.close()
