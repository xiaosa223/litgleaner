import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from litgleaner import bootstrap_args
from litgleaner.adapters.blobstore.local import LocalBlobStore
from litgleaner.adapters.common.source_capture import DurableSourceCapture
from litgleaner.adapters.documents.local import LocalDocumentText
from litgleaner.adapters.embeddings.fastembed import LocalEmbedder
from litgleaner.adapters.fakes.fulltext import FakeFullText
from litgleaner.adapters.fakes.library import FakeLibrary
from litgleaner.adapters.fakes.llm import FakeLLM
from litgleaner.adapters.fakes.parser import FakeParser
from litgleaner.adapters.fakes.publisher import FakePublisher
from litgleaner.adapters.fakes.source import FakeSource
from litgleaner.adapters.feishu.api import APP_ID_ENV, APP_SECRET_ENV, FeishuMessenger
from litgleaner.adapters.feishu.card import FeishuCardRenderer
from litgleaner.adapters.feishu.listener import FeishuListener, answerers_from
from litgleaner.adapters.feishu.publisher import FeishuPublisher
from litgleaner.adapters.fulltext.academic_browser import AcademicBrowserFullText
from litgleaner.adapters.fulltext.arxiv import ArxivFullText
from litgleaner.adapters.fulltext.browser import BrowserFullText
from litgleaner.adapters.fulltext.core import CoreFullText
from litgleaner.adapters.fulltext.crossref_tdm import CrossrefTdmFullText
from litgleaner.adapters.fulltext.europe_pmc import EuropePmcFullText
from litgleaner.adapters.fulltext.instsci import InstSciFullText
from litgleaner.adapters.fulltext.openaire import OpenAireFullText
from litgleaner.adapters.fulltext.openalex import OpenAlexFullText
from litgleaner.adapters.fulltext.semantic_scholar import SemanticScholarFullText
from litgleaner.adapters.fulltext.unpaywall import UnpaywallFullText
from litgleaner.adapters.fulltext.zenodo import ZenodoFullText
from litgleaner.adapters.llm.anthropic import AnthropicMessagesLLM
from litgleaner.adapters.llm.gemini import GeminiLLM
from litgleaner.adapters.llm.local_agent import LocalAgentLLM
from litgleaner.adapters.llm.openai import OpenAIChatLLM, OpenAIResponsesLLM
from litgleaner.adapters.parsers.academic_html import HtmlAcademicParser
from litgleaner.adapters.parsers.jats_xml import JatsXmlParser
from litgleaner.adapters.parsers.mineru_cloud import MinerUCloudParser
from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.adapters.renderers.plain_text import PlainTextRenderer
from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.adapters.sources.arxiv import ArxivSource
from litgleaner.adapters.sources.core import CoreSource
from litgleaner.adapters.sources.crossref import CrossrefSource
from litgleaner.adapters.sources.europe_pmc import EuropePmcSource
from litgleaner.adapters.sources.openalex import OpenAlexSource
from litgleaner.adapters.sources.openalex_venues import OpenAlexVenues
from litgleaner.adapters.sources.openreview import OpenReviewSource
from litgleaner.adapters.sources.pubmed import PubMedSource
from litgleaner.adapters.sources.rss import RssSource
from litgleaner.adapters.sources.semantic_scholar import SemanticScholarSource
from litgleaner.adapters.zotero.fulltext import ZoteroFullText
from litgleaner.adapters.zotero.local_api import default_key_file, read_local_key
from litgleaner.adapters.zotero.seed import build_seed_reader as _seed_reader
from litgleaner.adapters.zotero.source import ZoteroSource
from litgleaner.adapters.zotero.writer_local import ZoteroLocalLibrary
from litgleaner.application.context import AppContext, ChannelBinding, RuntimeSettings
from litgleaner.application.llm_gateway import LLMGateway, TaskRoute
from litgleaner.bootstrap_args import BuildArgs, _llm_key
from litgleaner.bootstrap_args import build_adapter as _build
from litgleaner.bootstrap_args import pick as _pick
from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, EmbeddingConfig, LoadedConfig
from litgleaner.infra.db.store import SqlStore
from litgleaner.infra.topic_files import DraftFiles
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.browser_bridge import AcademicBrowser, BrowserBridge
from litgleaner.ports.embedder import Embedder
from litgleaner.ports.fulltext import FullTextProvider, StructuredFormat
from litgleaner.ports.inbound import CardClick
from litgleaner.ports.library import ReferenceLibrary
from litgleaner.ports.llm import LLM
from litgleaner.ports.parser import Parser, StructuredParser
from litgleaner.ports.publisher import Publisher, Renderer
from litgleaner.ports.secrets import SecretStore
from litgleaner.ports.source import Source
from litgleaner.ports.source_capture import SourceRecipe
from litgleaner.ports.store import Store
from litgleaner.ports.venues import VenueDirectory

CONTACT_EMAIL = bootstrap_args.CONTACT_EMAIL
S2_KEY = "SEMANTIC_SCHOLAR_API_KEY"
CORE_KEY = "CORE_API_KEY"
ZOTERO_KEY = "ZOTERO_API_KEY"
OPENALEX_KEY = "OPENALEX_API_KEY"
NCBI_KEY = "NCBI_API_KEY"


SOURCES: Mapping[str, Callable[[BuildArgs], Source]] = {
    "fake_source": lambda a: FakeSource(
        a.name, a.path("records_file"), term_counts=bool(a.options.get("term_counts", False))
    ),
    "crossref": lambda a: CrossrefSource(a.name, a.options, contact_email=a.contact),
    "openalex": lambda a: OpenAlexSource(
        a.name, a.options, contact_email=a.contact, api_key=a.optional_secret(OPENALEX_KEY)
    ),
    "arxiv": lambda a: ArxivSource(a.name, a.options, contact_email=a.contact),
    "openreview": lambda a: OpenReviewSource(a.name, a.options, contact_email=a.contact),
    "pubmed": lambda a: PubMedSource(
        a.name, a.options, contact_email=a.contact, api_key=a.optional_secret(NCBI_KEY)
    ),
    "europe_pmc": lambda a: EuropePmcSource(a.name, a.options, contact_email=a.contact),
    "semantic_scholar": lambda a: SemanticScholarSource(
        a.name, a.options, contact_email=a.contact, api_key=a.optional_secret(S2_KEY)
    ),
    "core": lambda a: CoreSource(
        a.name, a.options, contact_email=a.contact, api_key=a.secret(CORE_KEY)
    ),
    "rss": lambda a: RssSource(a.name, a.options, contact_email=a.contact),
    "zotero": lambda a: ZoteroSource(
        a.name, a.options, contact_email=a.contact, api_key=a.optional_secret(ZOTERO_KEY)
    ),
}
FULLTEXT: Mapping[str, Callable[[BuildArgs], FullTextProvider]] = {
    "fake_fulltext": lambda _: FakeFullText(),
    "crossref_tdm": lambda a: CrossrefTdmFullText(a.options, contact_email=a.contact),
    "browser": lambda a: BrowserFullText(a.browser_bridge, a.options),
    "academic_browser": lambda a: AcademicBrowserFullText(
        a.academic_browser, a.options, automatic=True
    ),
    "instsci": lambda a: InstSciFullText(a.options_with_paths("runs_dir", commands=("command",))),
    "arxiv": lambda a: ArxivFullText(a.options, contact_email=a.contact),
    "europe_pmc": lambda a: EuropePmcFullText(a.options, contact_email=a.contact),
    "zenodo": lambda a: ZenodoFullText(a.options, contact_email=a.contact),
    "unpaywall": lambda a: UnpaywallFullText(a.options, contact_email=a.contact),
    "openaire": lambda a: OpenAireFullText(a.options),
    "openalex": lambda a: OpenAlexFullText(
        a.options, contact_email=a.contact, api_key=a.optional_secret(OPENALEX_KEY)
    ),
    "semantic_scholar": lambda a: SemanticScholarFullText(
        a.options, contact_email=a.contact, api_key=a.optional_secret(S2_KEY)
    ),
    "core": lambda a: CoreFullText(a.options, contact_email=a.contact, api_key=a.secret(CORE_KEY)),
    "zotero": lambda a: ZoteroFullText(
        a.options, contact_email=a.contact, api_key=a.optional_secret(ZOTERO_KEY)
    ),
}
STRUCTURED_PARSERS: Mapping[StructuredFormat, StructuredParser] = {
    "html": HtmlAcademicParser(),
    "jats_xml": JatsXmlParser(),
}
PARSERS: Mapping[str, Callable[[BuildArgs], Parser]] = {
    "fake_parser": lambda _: FakeParser(),
    "pdf_text": lambda _: PdfTextParser(),
    "mineru_cloud": lambda a: MinerUCloudParser(
        a.secret("MINERU_API_TOKEN"), a.options_with_paths("state_dir")
    ),
}


LLMS: Mapping[str, Callable[[BuildArgs], LLM]] = {
    "fake_llm": lambda _: FakeLLM(),
    "anthropic_messages": lambda a: AnthropicMessagesLLM(a.name, a.options, _llm_key(a)),
    "openai_chat": lambda a: OpenAIChatLLM(a.name, a.options, _llm_key(a)),
    "openai_responses": lambda a: OpenAIResponsesLLM(a.name, a.options, _llm_key(a)),
    CHATGPT_PLAN_PROTOCOL: bootstrap_args.chatgpt_plan,
    "gemini": lambda a: GeminiLLM(a.name, a.options, _llm_key(a)),
}
PUBLISHERS: Mapping[str, Callable[[BuildArgs], Publisher]] = {
    "fake_publisher": lambda a: FakePublisher(a.optional_path("output_file")),
    "feishu": lambda a: FeishuPublisher(
        a.options, FeishuMessenger(a.secret(APP_ID_ENV), a.secret(APP_SECRET_ENV))
    ),
}
LIBRARIES: Mapping[str, Callable[[BuildArgs], ReferenceLibrary]] = {
    "fake_library": lambda _: FakeLibrary(),
    "zotero_local": lambda a: ZoteroLocalLibrary(
        a.options, api_key=read_local_key(os.environ, default_key_file())
    ),
}
RENDERERS: Mapping[str, Callable[[], Renderer]] = {
    "plain_text": PlainTextRenderer,
    "feishu_card": FeishuCardRenderer,
}
VENUE_DIRECTORIES: Mapping[str, Callable[[BuildArgs], VenueDirectory]] = {
    "openalex": lambda a: OpenAlexVenues(a.options, a.contact, a.optional_secret(OPENALEX_KEY)),
}
EMBEDDERS: Mapping[str, Callable[[EmbeddingConfig, Path], Embedder]] = {
    "fastembed": lambda item, path: LocalEmbedder(
        item.model, item.dimensions, path, threads=item.threads, batch_size=item.batch_size
    ),
}


def build_model_client(config: LoadedConfig, name: str, secrets: SecretStore | None = None) -> LLM:
    return bootstrap_args.build_model_adapter(LLMS, config, name, secrets)


def _build_providers(
    config: LoadedConfig, secrets: SecretStore | None, *, allow_missing_keys: bool
) -> dict[str, LLM]:
    return {
        name: build_model_client(config, name, secrets)
        for name, provider in config.llm.providers.items()
        if bootstrap_args.mount_llm(name, provider, secrets, allow_missing_keys)
    }


def build_llm(
    config: LoadedConfig,
    store: Store,
    clock: Callable[[], datetime],
    secrets: SecretStore | None = None,
    *,
    allow_missing_keys: bool = False,
) -> LLMGateway:
    prompts = bootstrap_args.load_prompts(config)
    providers = _build_providers(config, secrets, allow_missing_keys=allow_missing_keys)
    routes: dict[str, TaskRoute] = {}
    for task, setting in config.llm.tasks.items():
        if setting.provider not in providers:
            if allow_missing_keys and setting.provider in config.llm.providers:
                continue
            raise ConfigError(f"LLM 任务 {task} 引用了未启用的提供方：{setting.provider}")
        routes[task] = TaskRoute(
            providers[setting.provider],
            setting.model,
            prompts[setting.prompt],
            provider_version=bootstrap_args.llm_provider_version(
                setting, config.llm.providers[setting.provider]
            ),
            daily_budget_usd=setting.daily_budget_usd,
            reasoning_effort=setting.reasoning_effort,
        )
    selected = config.llm.local_agents.selected
    if selected is not None:
        previous = config.llm.tasks.get("ask")
        prompt = prompts[previous.prompt if previous else "ask"]
        routes["ask"] = TaskRoute(
            LocalAgentLLM(f"local_{selected}", bootstrap_args.local_agent_options(config)),
            config.llm.local_agents.model or "default",
            prompt,
            provider_version=bootstrap_args.local_agent_version(config),
        )
    budget = config.llm.budget
    return LLMGateway(
        routes,
        store.runs,
        budget.daily_usd,
        clock,
        daily_tokens_unpriced=budget.daily_tokens_unpriced,
    )


def _build_channels(config: LoadedConfig) -> dict[str, ChannelBinding]:
    channels: dict[str, ChannelBinding] = {}
    for name, channel in config.channels.items():
        if channel.enabled:
            channels[name] = ChannelBinding(
                name=name,
                visibility=channel.visibility,
                renderer=_pick(RENDERERS, "渲染", channel.renderer)(),
                publisher=_build(PUBLISHERS, "发布", name, channel, config.root),
            )
    return channels


def build_library(config: LoadedConfig) -> ReferenceLibrary | None:
    library = config.app.library
    if library is None or not library.enabled:
        return None
    return _build(LIBRARIES, "文献库", library.adapter, library, config.root)


def build_embedder(config: LoadedConfig) -> Embedder | None:
    item = config.memory.embedding
    if not item.enabled:
        return None
    return _pick(EMBEDDERS, "本地嵌入", item.adapter)(item, config.embedding_cache_dir)


def build_feishu_listener(
    config: LoadedConfig, channel: str | None, on_click: Callable[[CardClick], None]
) -> tuple[FeishuListener, Callable[[str, str], None]]:
    channels = {
        name: item
        for name, item in config.channels.items()
        if item.enabled and item.adapter == "feishu" and channel in (None, name)
    }
    if not channels:
        raise ConfigError("inbound_disabled")
    name, settings = next(iter(channels.items()))
    envs = set.intersection(*(set(item.credentials_env) for item in channels.values()))
    args = BuildArgs(
        name, settings.options, config.root, {env: env for env in envs}, secrets=SystemSecretStore()
    )
    app_id, app_secret = args.secret(APP_ID_ENV), args.secret(APP_SECRET_ENV)
    allowed = {name: answerers_from(item.options) for name, item in channels.items()}
    listener = FeishuListener(
        app_id, app_secret, frozenset().union(*allowed.values()), on_click, channels=allowed
    )
    return listener, FeishuMessenger(app_id, app_secret).update


def build_sources_bundle(
    config: LoadedConfig,
    store: Store,
    blobs: BlobStore,
    clock: Callable[[], datetime],
    secrets: SecretStore | None = None,
) -> tuple[dict[str, Source], DurableSourceCapture, RuntimeSettings]:
    recipes: dict[str, SourceRecipe] = {}
    sources: dict[str, Source] = {}
    for name, item in config.sources.items():
        if not item.enabled:
            continue
        try:
            sources[name] = _build(
                SOURCES, "信号源", name, item, config.root, secrets=secrets, recipes=recipes
            )
        except ConfigError as error:
            if not bootstrap_args.can_skip_auto_zotero(item, error):
                raise
    capture = DurableSourceCapture(store.source_captures, blobs, clock, recipes, sources)
    return sources, capture, bootstrap_args.runtime_settings(config)


def _build_parser(config: LoadedConfig) -> Parser:
    if bootstrap_args.should_fallback_parser(config.app.parser):
        return PdfTextParser()
    return _build(PARSERS, "解析", config.app.parser.adapter, config.app.parser, config.root)


def _build_fulltext(
    config: LoadedConfig,
    bridge: BrowserBridge | None,
    browser: AcademicBrowser | None,
    *,
    allow_missing_email: bool,
) -> tuple[tuple[FullTextProvider, ...], FullTextProvider | None]:
    return bootstrap_args.fulltext_bindings(
        config.app.fulltext,
        lambda entry: _build(
            FULLTEXT,
            "全文",
            entry.adapter,
            entry,
            config.root,
            browser_bridge=bridge,
            academic_browser=browser,
        ),
        skip_unpaywall_without_email=allow_missing_email,
    )


def build_context(
    config: LoadedConfig,
    clock: Callable[[], datetime] | None = None,
    *,
    allow_missing_llm_keys: bool = False,
    browser_bridge: BrowserBridge | None = None,
    academic_browser: AcademicBrowser | None = None,
) -> AppContext:
    now = clock or (lambda: datetime.now(UTC))
    store = SqlStore(config.database_url)
    blobs = LocalBlobStore(config.path(config.app.blob_root))
    sources, capture, settings = build_sources_bundle(config, store, blobs, now)
    bridge = bootstrap_args.configured_browser_bridge(config, browser_bridge)
    dedicated = bootstrap_args.configured_academic_browser(config, academic_browser)
    fulltext, institutional = _build_fulltext(
        config, bridge, dedicated, allow_missing_email=allow_missing_llm_keys
    )
    return AppContext(
        store=store,
        sources=sources,
        fulltext=fulltext,
        institutional_fulltext=institutional,
        browser_bridge=bridge,
        academic_browser=dedicated,
        parser=_build_parser(config),
        structured_parsers=STRUCTURED_PARSERS,
        llm=build_llm(config, store, now, allow_missing_keys=allow_missing_llm_keys),
        channels=_build_channels(config),
        library=build_library(config),
        seed_reader=_seed_reader(config.sources, config.app.fulltext, config.app.library),
        embedder=build_embedder(config),
        documents=LocalDocumentText(),
        blobs=blobs,
        archive=LocalBlobStore(config.path(config.app.archive_dir)),
        clock=now,
        settings=settings,
        topics=config.topics,
        glossaries=config.glossaries,
        journal_sets=config.journal_sets,
        venue_catalog=config.venue_catalog,
        venue_directory=None
        if (venues := config.app.venues) is None or not venues.enabled
        else _build(VENUE_DIRECTORIES, "期刊目录", venues.adapter, venues, config.root),
        preprint_alias=lambda alias: alias.scheme in {"preprint", "arxiv", "biorxiv", "medrxiv"},
        rubrics=config.rubrics,
        routes=config.routes,
        source_capture=capture,
        topic_drafts=DraftFiles(config.settings_dir / "topics"),
    )


authorize_zotero = bootstrap_args.authorize_zotero
zotero_status = bootstrap_args.zotero_status
