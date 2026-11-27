"""模型设置的校验、密钥引用和原子持久化；不发模型请求。"""

import uuid
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import replace
from typing import get_args
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, AdapterConfig, LLMTask, LoadedConfig
from litgleaner.infra.config_overlay import LocalOverlay
from litgleaner.ports.model_settings import (
    USER_INITIATED_TASKS,
    CatalogDraft,
    ModelDraft,
    ModelProviderView,
    ModelSettingsView,
    ModelTask,
    ModelTaskView,
)
from litgleaner.ports.secrets import SecretStore

TASKS: tuple[ModelTask, ...] = get_args(ModelTask)


class SecretOverlay:
    """校验草稿时不写钥匙串，也不临时改进程环境变量。"""

    def __init__(self, store: SecretStore, name: str | None, value: str | None) -> None:
        self._store, self._name, self._value = store, name, value

    def get(self, name: str) -> str | None:
        return self._value if name == self._name else self._store.get(name)

    def set(self, name: str, value: str) -> None:
        self._store.set(name, value)

    def delete(self, name: str) -> None:
        self._store.delete(name)


def _safe_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    url = urlsplit(value)
    return urlunsplit((url.scheme, url.netloc.rsplit("@", 1)[-1], url.path, "", ""))


def _provider(
    name: str, provider: AdapterConfig, secrets: SecretStore, subscription_ready: bool
) -> ModelProviderView:
    subscription = provider.adapter == CHATGPT_PLAN_PROTOCOL
    key = (
        None
        if subscription
        else next((secrets.get(item) for item in provider.credentials_env), None)
    )
    return ModelProviderView(
        name,
        provider.adapter,
        provider.enabled,
        _safe_url(provider.options.get("base_url")),
        subscription_ready if subscription else bool(key),
        key[-4:] if key and len(key) > 4 else None,
        provider.adapter.startswith("fake_"),
    )


def _task_prices(
    config: LoadedConfig, provider_name: str | None, model: str | None
) -> tuple[float | None, float | None]:
    if not provider_name or not model:
        return None, None
    provider = config.llm.providers.get(provider_name)
    if provider and provider.adapter == CHATGPT_PLAN_PROTOCOL:
        return None, None
    prices = provider.options.get("prices") if provider else None
    entry = prices.get(model) if isinstance(prices, Mapping) else None
    if (
        isinstance(entry, list | tuple)
        and len(entry) == 2
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in entry)
    ):
        return float(entry[0]), float(entry[1])
    return None, None


def settings_view(
    config: LoadedConfig,
    secrets: SecretStore,
    protocols: tuple[str, ...],
    ready: set[str],
    *,
    subscription_ready: bool = False,
) -> ModelSettingsView:
    providers = tuple(
        _provider(name, item, secrets, subscription_ready)
        for name, item in config.llm.providers.items()
    )
    by_name = {provider.name: provider for provider in providers}
    tasks = []
    for name in TASKS:
        task = config.llm.tasks.get(name)
        selected = config.llm.local_agents.selected if name == "ask" else None
        provider = by_name.get(task.provider) if task else None
        logged_out = bool(
            provider and provider.protocol == CHATGPT_PLAN_PROTOCOL and not subscription_ready
        )
        demonstration = bool(
            task and task.provider in by_name and by_name[task.provider].demonstration
        )
        in_price, out_price = (
            (None, None)
            if selected or not task
            else _task_prices(config, task.provider, task.model)
        )
        tasks.append(
            ModelTaskView(
                name,
                f"local_{selected}" if selected else (task.provider if task else None),
                (config.llm.local_agents.model or "default")
                if selected
                else (task.model if task else None),
                name in ready and (bool(selected) or not (demonstration or logged_out)),
                demonstration and not selected,
                task.daily_budget_usd if task else None,
                in_price,
                out_price,
            )
        )
    return ModelSettingsView(providers, tuple(tasks), protocols, config.llm.budget.daily_usd)


def _task_settings(config: LoadedConfig, draft: ModelDraft) -> dict[ModelTask, LLMTask]:
    budgets = draft.task_budgets_usd
    if (
        not isinstance(budgets, Mapping)
        or set(budgets) - set(draft.tasks)
        or set(draft.tasks) - set(TASKS)
    ):
        raise InvalidRequest("model_task_budget_invalid")
    tasks = dict(config.llm.tasks)
    provider = config.llm.providers.get(draft.provider)
    for name in draft.tasks:
        old = config.llm.tasks.get(name)
        try:
            tasks[name] = LLMTask(
                provider=draft.provider,
                model=draft.model,
                prompt=old.prompt if old else name,
                daily_budget_usd=budgets.get(
                    name, old.daily_budget_usd if old else (0.2 if name == "relate" else None)
                ),
                reasoning_effort=(
                    old.reasoning_effort
                    if old
                    and (old.provider, old.model) == (draft.provider, draft.model)
                    and provider
                    and provider.adapter == draft.protocol
                    else None
                ),
            )
        except ValidationError:
            raise InvalidRequest("model_task_budget_invalid") from None
    return tasks


def _provider_options(old: AdapterConfig | None, draft: ModelDraft) -> dict[str, object]:
    same_protocol = old is not None and old.adapter == draft.protocol
    options = dict(old.options) if old and same_protocol else {}
    prices = dict(options.get("prices", {}))
    unknown = draft.input_price is None or draft.output_price is None
    requested_prices = None if unknown else [draft.input_price, draft.output_price]
    if draft.model not in prices or prices.get(draft.model) != requested_prices:
        prices[draft.model] = requested_prices  # None：价格未知（ADR 0013）
    options["prices"] = prices
    for name, default, value in (
        ("max_output_tokens", 4000, draft.max_output_tokens),
        ("structured", "native", draft.structured),
    ):
        if not same_protocol or options.get(name, default) != value:
            options[name] = value
    if draft.max_tokens_field is not None:
        options["max_tokens_field"] = draft.max_tokens_field
    previous_url = options.get("base_url")
    if draft.base_url and (
        not isinstance(previous_url, str) or previous_url.rstrip("/") != draft.base_url.rstrip("/")
    ):
        options["base_url"] = draft.base_url
    return options


def prepare(
    config: LoadedConfig, draft: ModelDraft, protocols: tuple[str, ...]
) -> tuple[LoadedConfig, str | None]:
    if draft.protocol not in protocols or not draft.tasks:
        raise InvalidRequest("model_settings_invalid")
    subscription = draft.protocol == CHATGPT_PLAN_PROTOCOL
    if subscription and set(draft.tasks) - set(USER_INITIATED_TASKS):
        raise InvalidRequest("subscription_background_task_unsupported")
    if subscription and draft.api_key is not None:
        raise InvalidRequest("subscription_api_key_unsupported")
    tasks = _task_settings(config, draft)
    used_by_others = [
        name
        for name, task in config.llm.tasks.items()
        if task.provider == draft.provider and name not in draft.tasks
    ]
    if used_by_others:
        if subscription and set(used_by_others) - set(USER_INITIATED_TASKS):
            raise InvalidRequest("subscription_background_task_unsupported")
        raise InvalidRequest("model_provider_used_by_other_tasks")
    old = config.llm.providers.get(draft.provider)
    credential = f"LITGLEANER_MODEL_{uuid.uuid4().hex.upper()}" if draft.api_key else None
    credentials = (
        ()
        if subscription
        else ((credential,) if credential else (old.credentials_env if old else ()))
    )
    provider = AdapterConfig(
        adapter=draft.protocol,
        credentials_env=credentials,
        options=_provider_options(old, draft),
    )
    providers = {**config.llm.providers, draft.provider: provider}
    settings = config.llm.model_copy(
        update={
            "providers": providers,
            "tasks": tasks,
            "budget": config.llm.budget.model_copy(update={"daily_usd": draft.daily_budget_usd}),
        }
    )
    return replace(config, llm=settings), credential


def catalog_candidate(
    config: LoadedConfig, source: CatalogDraft, protocols: tuple[str, ...]
) -> tuple[LoadedConfig, str | None]:
    """只为列模型构建一个临时提供方：沿用已保存的密钥引用，或用草稿里的新密钥。"""
    if source.protocol not in protocols:
        raise InvalidRequest("model_settings_invalid")
    old = config.llm.providers.get(source.provider)
    subscription = source.protocol == CHATGPT_PLAN_PROTOCOL
    if subscription and source.api_key is not None:
        raise InvalidRequest("subscription_api_key_unsupported")
    credential = f"LITGLEANER_MODEL_{uuid.uuid4().hex.upper()}" if source.api_key else None
    credentials = (
        ()
        if subscription
        else ((credential,) if credential else (old.credentials_env if old else ()))
    )
    options = dict(old.options) if old and old.adapter == source.protocol else {}
    keys = ("base_url", "auth_url", "token_url") if subscription else ("base_url", "headers")
    options = {key: options[key] for key in keys if key in options}
    if source.base_url:
        options["base_url"] = source.base_url
    provider = AdapterConfig(adapter=source.protocol, credentials_env=credentials, options=options)
    settings = config.llm.model_copy(
        update={"providers": {**config.llm.providers, source.provider: provider}}
    )
    return replace(config, llm=settings), credential


class ModelConfigFile:
    def __init__(self, config: LoadedConfig, secrets: SecretStore) -> None:
        self.config, self.secrets = config, secrets
        self.overlay = LocalOverlay.for_stem(
            config.settings_dir,
            "llm",
            "model_settings_read_failed",
            "model_settings_changed_on_disk",
            base_dir=config.base_dir,
        )
        self.path = self.overlay.path

    def commit(self, candidate: LoadedConfig, name: str | None, key: str | None) -> None:
        self.overlay.check_unchanged()
        try:
            if name and key:
                self.secrets.set(name, key)
            self.overlay.write_model(candidate.llm)
        except Exception:
            if name and key:
                with suppress(Exception):
                    self.secrets.delete(name)
            raise ConfigError("model_settings_save_failed") from None
        self.config = candidate

    def catalog(
        self, source: CatalogDraft, protocols: tuple[str, ...]
    ) -> tuple[LoadedConfig, str | None]:
        return catalog_candidate(self.config, source, protocols)
