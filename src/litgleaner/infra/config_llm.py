from collections.abc import Mapping
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from litgleaner.domain.base import FrozenModel
from litgleaner.ports.model_settings import USER_INITIATED_TASKS, ModelTask

CHATGPT_PLAN_PROTOCOL = "openai_chatgpt_plan"
ReasoningEffort = Literal["low", "medium", "high", "xhigh"]


class AdapterConfig(FrozenModel):
    adapter: str
    enabled: bool = True
    credentials_env: tuple[str, ...] = ()
    optional_env: tuple[str, ...] = ()
    options: Mapping[str, Any] = Field(default_factory=dict)


class LLMTask(FrozenModel):
    provider: str
    model: str
    prompt: str
    daily_budget_usd: float | None = Field(default=None, ge=0, strict=True, allow_inf_nan=False)
    reasoning_effort: ReasoningEffort | None = None


class LLMBudget(FrozenModel):
    daily_usd: float = Field(ge=0)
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
    def _restricted_tasks(self) -> "LLMFile":
        for name, task in self.tasks.items():
            provider = self.providers.get(task.provider)
            if provider is None:
                continue
            if provider.adapter == "acp" and name != "ask":
                raise ValueError("acp_ask_only")
            if provider.adapter == CHATGPT_PLAN_PROTOCOL and name not in USER_INITIATED_TASKS:
                raise ValueError("subscription_background_task_unsupported")
        return self

    @field_validator("favorite_models")
    @classmethod
    def _unique_favorites(cls, favorites: tuple[FavoriteModel, ...]) -> tuple[FavoriteModel, ...]:
        if len({(item.source, item.model) for item in favorites}) != len(favorites):
            raise ValueError("answerer_favorites_invalid")
        return favorites
