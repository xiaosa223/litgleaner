import os
import threading
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from litgleaner.adapters.llm.local_agent import LocalAgentLLM, discover_agents
from litgleaner.application import embeddings
from litgleaner.application.context import AppContext
from litgleaner.application.llm_gateway import LLMGateway
from litgleaner.application.model_setup import probe_agent
from litgleaner.application.topic_setup import define_topic, revise_topic, with_confirmed_query
from litgleaner.application.topics import ACTIVE, activate_topic, pause_topic
from litgleaner.bootstrap import LLMS, build_llm, build_model_client, build_sources_bundle
from litgleaner.bootstrap_args import has_declared_llm_key
from litgleaner.domain.errors import ConfigError, InvalidRequest, NotFound
from litgleaner.domain.glossary import Glossary, GlossaryTerm
from litgleaner.domain.topic import Topic, TopicQuery
from litgleaner.infra.answerer_settings import AnswererSettings, agent_preferences
from litgleaner.infra.autostart import build_autostart
from litgleaner.infra.chatgpt_oauth import ChatGPTLogin, ChatGPTTokens
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, LoadedConfig
from litgleaner.infra.language_settings import LanguageConfigFile, language_view
from litgleaner.infra.local_gateway import detect_local_gateway
from litgleaner.infra.model_settings import ModelConfigFile, SecretOverlay, prepare, settings_view
from litgleaner.infra.rubric_runtime import RubricRuntime
from litgleaner.infra.run_lock import try_run_lock
from litgleaner.infra.source_settings import SourceConfigFile, sources_view
from litgleaner.infra.topic_files import TopicFiles
from litgleaner.ports.answerers import AnswerersView, FavoriteRef
from litgleaner.ports.llm import LLM
from litgleaner.ports.local_agents import AgentProbe, AgentSettingsView, AgentView
from litgleaner.ports.model_settings import (
    CatalogDraft,
    ModelDraft,
    ModelSettingsView,
    SubscriptionAuthView,
    SubscriptionLoginView,
    probe_output_tokens,
)
from litgleaner.ports.secrets import SecretStore
from litgleaner.ports.source_settings import (
    AutostartSettingsView,
    EmbeddingSettingsView,
    LanguageSettingsView,
    ReembedSummary,
    SourceSettingsView,
)
from litgleaner.ports.topic_settings import ProfileChange, TopicFields, TopicProfile


class ModelRuntime:
    """配置更新发布新快照，正在执行的请求继续使用原来的快照。"""

    def __init__(self, config: LoadedConfig, ctx: AppContext, secrets: SecretStore) -> None:
        self._lock = threading.RLock()
        self._file = ModelConfigFile(config, secrets)
        self._sources = SourceConfigFile(config)
        self._language = LanguageConfigFile(config)
        self._autostart = build_autostart(config.settings_dir, config.bundle_dir)
        self._topics = TopicFiles(config.settings_dir / "topics")
        self._ctx = ctx
        self.rubric_settings = RubricRuntime(
            config.settings_dir, self._lock, self.snapshot, self._publish_context
        )
        self._protocols = tuple(name for name in LLMS if not name.startswith("fake_"))
        self._discovered_agents: tuple[Any, ...] | None = None
        self._agents_lock = threading.Lock()
        auth_options = next(
            (
                item.options
                for item in config.llm.providers.values()
                if item.adapter == CHATGPT_PLAN_PROTOCOL
            ),
            {},
        )
        directory = config.database_path.parent
        self._subscription = ChatGPTLogin(
            ChatGPTTokens(secrets, auth_options, directory=directory), directory
        )
        self._answerers = AnswererSettings(
            self._file,
            self._lock,
            agents=lambda refresh: self.agents_view(refresh=refresh),
            ready=lambda name, provider: has_declared_llm_key(name, provider, secrets),
            client=lambda candidate, name: build_model_client(candidate, name, secrets),
            commit=self._save_answerer_config,
        )

    def _publish_context(self, ctx: AppContext) -> None:
        self._ctx = ctx

    def _agents(self, *, refresh: bool = False) -> tuple[Any, ...]:
        with self._agents_lock:
            if self._discovered_agents is None or refresh:
                self._discovered_agents = discover_agents()
            return self._discovered_agents

    def snapshot(self) -> AppContext:
        with self._lock:
            return self._ctx

    def view(self) -> ModelSettingsView:
        local_gateway = detect_local_gateway()
        with self._lock:
            view = self._model_view(self._file.config, self._file.secrets, self._ctx.llm)
        return replace(view, local_gateway=local_gateway)

    def _model_view(
        self, config: LoadedConfig, secrets: SecretStore, gateway: LLMGateway
    ) -> ModelSettingsView:
        auth = self.subscription_status()
        view = settings_view(
            config, secrets, self._protocols, set(gateway.routes), subscription_ready=auth.logged_in
        )
        return replace(view, subscription_auth=auth)

    def subscription_login(self) -> SubscriptionLoginView:
        return self._subscription.start()

    def subscription_status(self) -> SubscriptionAuthView:
        return self._subscription.status()

    def subscription_logout(self) -> SubscriptionAuthView:
        return self._subscription.logout()

    def cancel_subscription_login(self) -> None:
        self._subscription.cancel()

    def _require_subscription(self, protocol: str) -> None:
        if protocol == CHATGPT_PLAN_PROTOCOL and not self.subscription_status().logged_in:
            raise InvalidRequest("subscription_login_required")

    def language_view(self) -> LanguageSettingsView:
        with self._lock:
            return language_view(self._file.config)

    def save_language(self, ui: str, reading: str) -> LanguageSettingsView:
        with self._lock:
            candidate = self._language.save(self._file.config, ui, reading)
            language = language_view(candidate)
            settings = replace(
                self._ctx.settings, ui_language=language.ui, reading_language=language.reading
            )
            self._file.config = self._sources.config = candidate
            self._ctx = replace(self._ctx, settings=settings)
            return language

    def client(self, draft: ModelDraft) -> LLM:
        with self._lock:
            probe = replace(draft, max_output_tokens=probe_output_tokens(draft))
            candidate, name = prepare(self._file.config, probe, self._protocols)
            self._require_subscription(draft.protocol)
            return build_model_client(
                candidate, draft.provider, SecretOverlay(self._file.secrets, name, draft.api_key)
            )

    def catalog_client(self, source: CatalogDraft) -> LLM:
        with self._lock:
            candidate, name = self._file.catalog(source, self._protocols)
            self._require_subscription(source.protocol)
            secrets = SecretOverlay(self._file.secrets, name, source.api_key)
            return build_model_client(candidate, source.provider, secrets)

    def save(self, draft: ModelDraft) -> ModelSettingsView:
        with self._lock:
            candidate, name = prepare(self._file.config, draft, self._protocols)
            self._require_subscription(draft.protocol)
            secrets = SecretOverlay(self._file.secrets, name, draft.api_key)
            try:
                build_model_client(candidate, draft.provider, secrets).close()
                gateway = self._build_gateway(candidate, secrets)
                view = self._model_view(candidate, secrets, gateway)
            except ConfigError:
                raise ConfigError("model_settings_invalid") from None
            self._commit_models(candidate, gateway, name, draft.api_key)
            return view

    def agents_view(self, *, refresh: bool = False) -> AgentSettingsView:
        return self._agent_settings(self._agents(refresh=refresh))

    def _agent_settings(self, discovered: tuple[Any, ...]) -> AgentSettingsView:
        with self._lock:
            preferences = self._file.config.llm.local_agents
            return AgentSettingsView(
                tuple(
                    AgentView(
                        item.id,
                        item.name,
                        item.installed,
                        item.supported,
                        item.id not in preferences.disabled,
                        item.id == preferences.selected,
                        item.version,
                        item.detail,
                        getattr(item, "models", ()),
                        getattr(item, "default_model", None),
                        getattr(item, "default_effort", None),
                    )
                    for item in discovered
                ),
                preferences.selected,
                preferences.model,
                preferences.reasoning_effort,
            )

    def save_agents(
        self,
        selected: str | None,
        disabled: tuple[str, ...],
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AgentSettingsView:
        discovered = self._agents()
        with self._lock:
            agents = self._agent_settings(discovered)
            if set(disabled) - {item.id for item in agents.agents}:
                raise InvalidRequest("请选择列表中的本机 Agent")
            preferences = agent_preferences(
                agents, selected, tuple(sorted(set(disabled))), model, reasoning_effort
            )
            config = self._file.config
            candidate = replace(
                config, llm=config.llm.model_copy(update={"local_agents": preferences})
            )
            self._commit_models(candidate, self._build_gateway(candidate, self._file.secrets))
        return self._agent_settings(discovered)

    def warm(self) -> None:
        self._answerers.answerers_view()

    def answerers_view(self, *, refresh: bool = False) -> AnswerersView:
        return self._answerers.answerers_view(refresh=refresh)

    def select_answerer(self, source: str, model: str | None, effort: str | None) -> AnswerersView:
        return self._answerers.select_answerer(source, model, effort)

    def save_favorites(self, favorites: tuple[FavoriteRef, ...]) -> AnswerersView:
        return self._answerers.save_favorites(favorites)

    def _build_gateway(self, candidate: LoadedConfig, secrets: SecretStore) -> LLMGateway:
        return build_llm(
            candidate, self._ctx.store, self._ctx.clock, secrets, allow_missing_keys=True
        )

    def _save_answerer_config(self, candidate: LoadedConfig, rebuild: bool) -> None:
        try:
            gateway = self._build_gateway(candidate, self._file.secrets) if rebuild else None
        except ConfigError:
            raise ConfigError("model_settings_invalid") from None
        self._commit_models(candidate, gateway)

    def _commit_models(
        self,
        candidate: LoadedConfig,
        gateway: LLMGateway | None,
        name: str | None = None,
        key: str | None = None,
    ) -> None:
        self._file.commit(candidate, name, key)
        self._sources.config = candidate
        if gateway is not None:
            self._ctx = replace(self._ctx, llm=gateway)

    def test_agent(self, agent: str) -> AgentProbe:
        info = next((item for item in self._agents() if item.id == agent), None)
        if info is None or not info.installed or not info.supported:
            return AgentProbe(False, "agent_unavailable")
        with self._lock:
            if agent in self._file.config.llm.local_agents.disabled:
                return AgentProbe(False, "agent_disabled")
            ctx = self._ctx
        return probe_agent(
            ctx,
            LocalAgentLLM(
                f"local_{agent}", {"agent": agent, "timeout_seconds": 60, "reasoning_effort": "low"}
            ),
        )

    def create(self, fields: TopicFields) -> Topic:
        with self._lock:
            topic = define_topic(fields, self._ctx.topics.keys(), self._ctx.rubrics)
            self._topics.create(topic)
            self._ctx = replace(self._ctx, topics={**self._ctx.topics, topic.id: topic})
            return topic

    def apply_query(
        self,
        topic_id: str,
        query: TopicQuery,
        glossary: tuple[GlossaryTerm, ...],
        anchor_dois: tuple[str, ...] = (),
    ) -> Topic:
        with self._lock:
            before = self._topic(topic_id)
            seeds = before.seeds.model_copy(update={"anchor_dois": anchor_dois})
            after = before.model_copy(update={"query": query, "seeds": seeds})
            terms = Glossary(target_lang=self._ctx.settings.reading_language, terms=glossary)
            self._topics.update(before, after, terms)
            self._ctx = with_confirmed_query(self._ctx, after, terms)
            self._refresh_state(topic_id, activate_new=True)
            return after

    def update_profile(self, topic_id: str, profile: TopicProfile) -> ProfileChange:
        with self._lock:
            before = self._topic(topic_id)
            after = revise_topic(before, profile)
            if after != before:
                self._topics.update(before, after)
                self._ctx = replace(self._ctx, topics={**self._ctx.topics, topic_id: after})
            self._refresh_state(topic_id, activate_new=False)
            return ProfileChange(after, after.topic_hash != before.topic_hash)

    def set_tracking(self, topic_id: str, *, active: bool) -> None:
        with self._lock:
            if not active:
                pause_topic(self._ctx, topic_id)
            else:
                activate_topic(self._ctx, topic_id)

    def reload_topics(self) -> None:
        with self._lock:
            topics, glossaries = self._topics.load_all(
                self._ctx.rubrics.keys(), self._ctx.journal_sets.keys()
            )
            if topics != self._ctx.topics or glossaries != self._ctx.glossaries:
                self._ctx = replace(self._ctx, topics=topics, glossaries=glossaries)

    def sources_view(self) -> SourceSettingsView:
        with self._lock:
            return sources_view(self._sources.config, self._file.secrets, self._ctx.sources.keys())

    def save_sources(self, enabled: Mapping[str, bool]) -> SourceSettingsView:
        with self._lock:
            candidate = self._sources.prepare(self._file.config, enabled, self._file.secrets)
            built_sources, capture, settings = build_sources_bundle(
                candidate,
                self._ctx.store,
                self._ctx.blobs,
                self._ctx.clock,
                secrets=self._file.secrets,
            )
            self._sources.commit(candidate)
            self._file.config = candidate
            self._ctx = replace(
                self._ctx,
                sources=built_sources,
                source_capture=capture,
                settings=settings,
            )
            return sources_view(candidate, self._file.secrets, built_sources.keys())

    def autostart_view(self) -> AutostartSettingsView:
        return self._autostart.view()

    def save_autostart(self, enabled: bool) -> AutostartSettingsView:
        return self._autostart.save(enabled)

    def embeddings_view(self) -> EmbeddingSettingsView:
        with self._lock:
            ctx, config = self._ctx, self._file.config
        plan = embeddings.preview(ctx)
        model = plan.model
        return EmbeddingSettingsView(
            enabled=config.memory.embedding.enabled,
            model=model.model if model else None,
            dimensions=model.dimensions if model else None,
            available=bool(model and model.available),
            total_papers=plan.total,
            cached=plan.cached,
            pending=len(plan.pending_paper_ids),
            reason=model.reason if model else None,
            runtime_installed=model.runtime_available if model else True,
            bundled=bool(os.environ.get("LITGLEANER_BUNDLED_EMBEDDINGS")),
        )

    def run_reembed(self) -> ReembedSummary:
        with self._lock:
            ctx, config = self._ctx, self._file.config
        bundled = bool(os.environ.get("LITGLEANER_BUNDLED_EMBEDDINGS"))
        with try_run_lock(config) as acquired:
            if not acquired:
                raise InvalidRequest("后台流程正在运行，请稍后再执行本地向量计算")
            if ctx.embedder is not None and not ctx.embedder.describe().runtime_available:
                state = "not_included" if bundled else "missing"
                raise InvalidRequest(f"embedding_runtime_{state}")
            result = embeddings.reembed(ctx)
        return ReembedSummary(result.created, result.reused, len(result.changed_paper_ids))

    def _topic(self, topic_id: str) -> Topic:
        if (topic := self._ctx.topics.get(topic_id)) is None:
            raise NotFound(f"未找到主题：{topic_id}")
        return topic

    def _refresh_state(self, topic_id: str, *, activate_new: bool) -> None:
        """启用中的课题立即换成新定义；暂停的保持暂停，从未启用的只在确认检索式时启用。"""
        state = self._ctx.store.judgments.get_topic_state(topic_id)
        if (state is None and activate_new) or (state is not None and state.status == ACTIVE):
            activate_topic(self._ctx, topic_id)
