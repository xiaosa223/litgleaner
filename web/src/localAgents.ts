import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export type ReasoningEffort = "low" | "medium" | "high" | "xhigh";

export interface LocalAgent {
  id: string;
  name: string;
  installed: boolean;
  supported: boolean;
  enabled: boolean;
  selected: boolean;
  version: string | null;
  detail: string | null;
  models?: string[];
  default_model?: string | null;
  default_effort?: ReasoningEffort | null;
}

export interface AgentSettingsView {
  agents: LocalAgent[];
  selected: string | null;
  model?: string | null;
  reasoning_effort?: ReasoningEffort | null;
}

export interface AgentSettingsBody {
  selected: string | null;
  disabled: string[];
  model?: string | null;
  reasoning_effort?: ReasoningEffort | null;
}

export interface AgentProbeResult {
  ok: boolean;
  code: string | null;
}

export function agentSettingsBody(
  view: AgentSettingsView,
  selected = view.selected,
  options?: { model?: string | null; reasoning_effort?: ReasoningEffort | null },
): AgentSettingsBody {
  const body: AgentSettingsBody = {
    selected,
    disabled: view.agents.filter((agent) => !agent.enabled).map((agent) => agent.id),
  };
  const sameAgent = selected !== null && selected === view.selected;
  const model = options && "model" in options ? options.model : sameAgent ? view.model : undefined;
  const effort =
    options && "reasoning_effort" in options
      ? options.reasoning_effort
      : sameAgent
        ? view.reasoning_effort
        : undefined;
  if (model !== undefined) body.model = selected ? model : null;
  if (effort !== undefined) body.reasoning_effort = selected ? effort : null;
  return body;
}

/** 禁用当前问答 Agent 时一并撤销选择，让服务端恢复之前的 API 路由。 */
export function toggleAgent(view: AgentSettingsView, id: string, ui: UILanguage = getUILanguage()): AgentSettingsBody {
  const agent = view.agents.find((item) => item.id === id);
  if (!agent) throw new Error(MESSAGES[ui].settings.localAgents.missingAgentError);
  const disabled = new Set(agentSettingsBody(view).disabled);
  if (agent.enabled) disabled.add(id);
  else disabled.delete(id);
  return {
    selected: agent.enabled && view.selected === id ? null : view.selected,
    disabled: [...disabled],
  };
}

export function canSelectAgent(agent: LocalAgent): boolean {
  return agent.enabled && agent.installed && agent.supported;
}

export function agentStatus(agent: LocalAgent, ui: UILanguage = getUILanguage()): string {
  const m = MESSAGES[ui].settings.localAgents;
  if (!agent.enabled) return m.statusDisabled;
  if (!agent.installed) return m.statusNotInstalled;
  if (!agent.supported) return m.statusUnsupported;
  if (agent.selected) return m.statusSelected;
  return m.statusInstalledIdle;
}

export function agentProbeMessage(code: string | null, ui: UILanguage = getUILanguage()): string {
  const m = MESSAGES[ui].settings.localAgents;
  if (code === "budget_exceeded") return m.probeBudgetExceeded;
  if (code === "local_agent_tool_call_blocked") return m.probeToolCallBlocked;
  if (code?.includes("not_installed") || code?.includes("not_found") || code === "agent_unavailable") return m.probeUnavailable;
  if (code?.includes("unsupported")) return m.probeUnsupported;
  if (code?.includes("disabled")) return m.probeDisabled;
  if (code?.includes("timeout")) return m.probeTimeout;
  return m.probeFailed;
}

export interface AnswererClient {
  test: (agent: string) => Promise<AgentProbeResult>;
  save: (body: AgentSettingsBody) => Promise<AgentSettingsView>;
}

export async function chooseAnswerer(
  view: AgentSettingsView,
  id: string | null,
  client: AnswererClient,
  ui: UILanguage = getUILanguage(),
): Promise<{ view: AgentSettingsView | null; message: string }> {
  const m = MESSAGES[ui].settings.localAgents;
  if (id === null) return { view: await client.save(agentSettingsBody(view, null)), message: m.switchedToApi };
  const agent = view.agents.find((item) => item.id === id);
  if (!agent || !canSelectAgent(agent)) return { view: null, message: m.cannotSelect };
  const result = await client.test(id);
  if (!result.ok) return { view: null, message: agentProbeMessage(result.code, ui) };
  return { view: await client.save(agentSettingsBody(view, id)), message: formatMessage(m.connectedMsg, { name: agent.name }) };
}
