import re
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from threading import RLock
from time import monotonic
from typing import cast

from pydantic import ValidationError

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.config import (
    AdapterConfig,
    LLMFile,
    LLMTask,
    LoadedConfig,
    LocalAgentPreferences,
    ReasoningEffort,
)
from litgleaner.infra.model_settings import ModelConfigFile
from litgleaner.ports.answerers import (
    ANSWERER_MODEL_PATTERN,
    AnswererCurrent,
    AnswererModel,
    AnswererSource,
    AnswerersView,
    FavoriteRef,
)
from litgleaner.ports.llm import LLM, ModelCatalog, ModelInfo
from litgleaner.ports.local_agents import AgentSettingsView, AgentView

_EFFORTS = ("low", "medium", "high", "xhigh")
_CATALOG_TTL = 600


@dataclass(frozen=True)
class _Catalog:
    provider: AdapterConfig
    expires: float
    models: tuple[ModelInfo, ...]
    error: str | None = None


class AnswererSettings:
    def __init__(
        self,
        file: ModelConfigFile,
        lock: RLock,
        *,
        agents: Callable[[bool], AgentSettingsView],
        ready: Callable[[str, AdapterConfig], bool],
        client: Callable[[LoadedConfig, str], LLM],
        commit: Callable[[LoadedConfig, bool], None],
    ) -> None:
        self._file = file
        self._lock = lock
        self._agents = agents
        self._ready = ready
        self._client = client
        self._commit = commit
        self._catalogs: dict[str, _Catalog] = {}

    def answerers_view(self, *, refresh: bool = False) -> AnswerersView:
        agents = self._agents(refresh)
        with self._lock:
            config = self._file.config
        return self._view(config, agents, fetch=True, refresh=refresh)

    def select_answerer(self, source: str, model: str | None, effort: str | None) -> AnswerersView:
        kind, _, name = source.partition(":")
        agents = self._agents(False)
        with self._lock:
            config = self._file.config
            if kind == "agent":
                agent = next((item for item in agents.agents if item.id == name), None)
                if agent is None:
                    raise InvalidRequest("answerer_unknown")
                if not _agent_available(agent):
                    raise InvalidRequest("answerer_unavailable")
                preferences = agent_preferences(
                    agents, name, config.llm.local_agents.disabled, model, effort
                )
                llm = config.llm.model_copy(update={"local_agents": preferences})
            elif kind == "api":
                llm = self._select_api(config.llm, name, model, effort)
            else:
                raise InvalidRequest("answerer_unknown")
            candidate = replace(config, llm=llm)
            view = self._view(candidate, agents)
            self._commit(candidate, True)
            return view

    def save_favorites(self, favorites: tuple[FavoriteRef, ...]) -> AnswerersView:
        agents = self._agents(False)
        with self._lock:
            config = self._file.config
            try:
                llm = LLMFile.model_validate(
                    {
                        **config.llm.model_dump(),
                        "favorite_models": [
                            {"source": item.source, "model": item.model} for item in favorites
                        ],
                    }
                )
            except ValidationError:
                raise InvalidRequest("answerer_favorites_invalid") from None
            candidate = replace(config, llm=llm)
            view = self._view(candidate, agents)
            self._commit(candidate, False)
            return view

    def _select_api(
        self, llm: LLMFile, name: str, model: str | None, effort: str | None
    ) -> LLMFile:
        provider = llm.providers.get(name)
        if provider is None or not provider.enabled or not self._ready(name, provider):
            raise InvalidRequest("answerer_unknown")
        if (
            model is None
            or not 1 <= len(model) <= 200
            or not re.fullmatch(ANSWERER_MODEL_PATTERN, model)
        ):
            raise InvalidRequest("answerer_model_invalid")
        if effort is not None:
            cached = self._cached(name, provider)
            if cached is None or not any(
                item.id == model and effort in item.reasoning_levels for item in cached.models
            ):
                raise InvalidRequest("answerer_effort_unsupported")
        previous = llm.tasks.get("ask")
        task = LLMTask(
            provider=name,
            model=model,
            prompt=previous.prompt if previous else "ask",
            daily_budget_usd=previous.daily_budget_usd if previous else None,
            reasoning_effort=cast(ReasoningEffort | None, effort),
        )
        preferences = LocalAgentPreferences(disabled=llm.local_agents.disabled)
        return llm.model_copy(
            update={"tasks": {**llm.tasks, "ask": task}, "local_agents": preferences}
        )

    def _cached(self, name: str, provider: AdapterConfig) -> _Catalog | None:
        with self._lock:
            entry = self._catalogs.get(name)
            if entry is not None and entry.provider == provider and monotonic() < entry.expires:
                return entry
        return None

    def _fetch(self, config: LoadedConfig, name: str, provider: AdapterConfig) -> _Catalog:
        models: tuple[ModelInfo, ...] = ()
        error = None
        try:
            with closing(self._client(config, name)) as client:
                if isinstance(client, ModelCatalog):
                    models = client.list_models()
        except Exception:
            models, error = (), "model_catalog_unavailable"
        entry = _Catalog(provider, monotonic() + _CATALOG_TTL, models, error)
        with self._lock:
            if self._file.config.llm.providers.get(name) == provider:
                self._catalogs[name] = entry
        return entry

    def _view(
        self,
        config: LoadedConfig,
        agents: AgentSettingsView,
        *,
        fetch: bool = False,
        refresh: bool = False,
    ) -> AnswerersView:
        sources = [_agent_source(item) for item in agents.agents if _agent_available(item)]
        for name, provider in config.llm.providers.items():
            if provider.enabled and self._ready(name, provider):
                entry = None if refresh else self._cached(name, provider)
                if fetch and entry is None:
                    entry = self._fetch(config, name, provider)
                sources.append(_api_source(config.llm, name, provider, entry))
        favorites = tuple(
            FavoriteRef(item.source, item.model) for item in config.llm.favorite_models
        )
        return AnswerersView(tuple(sources), _current(config.llm), favorites)


def agent_preferences(
    agents: AgentSettingsView,
    selected: str | None,
    disabled: tuple[str, ...],
    model: str | None,
    effort: str | None,
) -> LocalAgentPreferences:
    if selected is None:
        return LocalAgentPreferences(disabled=disabled)
    item = next((item for item in agents.agents if item.id == selected), None)
    if item is None:
        raise InvalidRequest("请选择列表中的本机 Agent")
    if selected in disabled:
        raise InvalidRequest("请先启用这个 Agent，再用于论文问答")
    if not item.installed or not item.supported:
        raise InvalidRequest("这个 Agent 暂时无法连接，请先安装或选择其他 Agent")
    try:
        return LocalAgentPreferences(
            selected=selected,
            disabled=disabled,
            model=model.strip() if model and model != "default" else None,
            reasoning_effort=cast(ReasoningEffort, effort) if effort in _EFFORTS else None,
        )
    except ValidationError:
        raise InvalidRequest("answerer_model_invalid") from None


def _agent_available(item: AgentView) -> bool:
    return item.enabled and item.installed and item.supported


def _agent_source(item: AgentView) -> AnswererSource:
    ids = dict.fromkeys(item.models)
    if item.default_model is not None:
        ids[item.default_model] = None
    return AnswererSource(
        f"agent:{item.id}",
        "agent",
        item.name,
        None,
        tuple(AnswererModel(model, model, _EFFORTS) for model in ids),
        item.default_model,
        custom_model=True,
    )


def _api_source(
    llm: LLMFile, name: str, provider: AdapterConfig, catalog: _Catalog | None
) -> AnswererSource:
    models = {
        item.id: AnswererModel(item.id, item.id, item.reasoning_levels)
        for item in (catalog.models if catalog else ())
    }
    prices = provider.options.get("prices")
    if isinstance(prices, Mapping):
        for model in prices:
            if isinstance(model, str):
                models.setdefault(model, AnswererModel(model, model))
    for task in llm.tasks.values():
        if task.provider == name:
            models.setdefault(task.model, AnswererModel(task.model, task.model))
    return AnswererSource(
        f"api:{name}",
        "api",
        name,
        provider.adapter,
        tuple(models.values()),
        None,
        custom_model=True,
        demonstration=provider.adapter.startswith("fake_"),
        error=catalog.error if catalog else None,
    )


def _current(llm: LLMFile) -> AnswererCurrent:
    agent = llm.local_agents
    if agent.selected is not None:
        return AnswererCurrent(f"agent:{agent.selected}", agent.model, agent.reasoning_effort)
    if (task := llm.tasks.get("ask")) is not None:
        return AnswererCurrent(f"api:{task.provider}", task.model, task.reasoning_effort)
    return AnswererCurrent(None, None, None)
