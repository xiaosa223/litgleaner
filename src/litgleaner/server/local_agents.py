"""本机问答助手设置；沿用本机会话鉴权和 CSRF。"""

from typing import Literal, cast

from fastapi import FastAPI, Request
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.local_agents import AgentProbe, AgentSettings, AgentSettingsView
from litgleaner.server.schemas import _Body


class AgentBody(_Body):
    selected: str | None = Field(default=None, min_length=1, max_length=48)
    disabled: list[str] = Field(default_factory=list, max_length=32)
    model: str | None = Field(
        default=None, min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9._:/-]+$"
    )
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] | None = None


class ProbeBody(_Body):
    agent: str = Field(min_length=1, max_length=48)


def _settings(request: Request) -> AgentSettings:
    settings = request.app.state.model_settings
    if settings is None or not hasattr(settings, "agents_view"):
        raise InvalidRequest("本机 Agent 设置暂不可用，请从领读器常驻服务启动")
    return cast(AgentSettings, settings)


def install_agent_routes(app: FastAPI) -> None:
    @app.get("/api/settings/agents")
    def agents(request: Request, refresh: bool = False) -> AgentSettingsView:
        return _settings(request).agents_view(refresh=refresh)

    @app.put("/api/settings/agents")
    def save(request: Request, body: AgentBody) -> AgentSettingsView:
        return _settings(request).save_agents(
            body.selected,
            tuple(body.disabled),
            body.model,
            body.reasoning_effort,
        )

    @app.post("/api/settings/agents/test")
    def test(request: Request, body: ProbeBody) -> AgentProbe:
        return _settings(request).test_agent(body.agent)
