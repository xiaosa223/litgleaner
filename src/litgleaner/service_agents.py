from collections.abc import Iterable

from litgleaner.adapters.llm.local_agent import LocalAgentInfo, LocalAgentLLM
from litgleaner.application.context import AppContext
from litgleaner.application.model_setup import probe_agent
from litgleaner.bootstrap_args import local_agent_options
from litgleaner.infra.config import LoadedConfig
from litgleaner.ports.local_agents import AgentProbe


def probe_local_agent(
    ctx: AppContext, config: LoadedConfig, discovered: Iterable[LocalAgentInfo], agent: str
) -> AgentProbe:
    info = next((item for item in discovered if item.id == agent), None)
    if info is None or not info.installed or not info.supported:
        return AgentProbe(False, "agent_unavailable")
    if agent in config.llm.local_agents.disabled:
        return AgentProbe(False, "agent_disabled")
    options = {
        **local_agent_options(config),
        "agent": agent,
        "timeout_seconds": 60,
        "reasoning_effort": "low",
    }
    return probe_agent(ctx, LocalAgentLLM(f"local_{agent}", options))
