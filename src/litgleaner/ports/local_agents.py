"""本机问答助手的发现、偏好和显式连接测试。"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AgentView:
    id: str
    name: str
    installed: bool
    supported: bool
    enabled: bool
    selected: bool
    version: str | None = None
    detail: str | None = None
    models: tuple[str, ...] = ()
    default_model: str | None = None
    default_effort: str | None = None


@dataclass(frozen=True)
class AgentSettingsView:
    agents: tuple[AgentView, ...]
    selected: str | None
    model: str | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class AgentProbe:
    ok: bool
    code: str | None = None


class AgentSettings(Protocol):
    def agents_view(self, *, refresh: bool = False) -> AgentSettingsView: ...
    def save_agents(
        self,
        selected: str | None,
        disabled: tuple[str, ...],
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AgentSettingsView: ...
    def test_agent(self, agent: str) -> AgentProbe: ...
