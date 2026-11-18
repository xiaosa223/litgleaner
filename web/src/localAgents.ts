export type ReasoningEffort = "low" | "medium" | "high" | "xhigh";

export const EFFORT_OPTIONS: { value: ReasoningEffort | null; label: string }[] = [
  { value: null, label: "默认" },
  { value: "low", label: "低" },
  { value: "medium", label: "中" },
  { value: "high", label: "高" },
  { value: "xhigh", label: "超高" },
];

export function effortLabel(effort: ReasoningEffort | string | null | undefined): string {
  return EFFORT_OPTIONS.find((item) => item.value === (effort ?? null))?.label ?? String(effort);
}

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
export function toggleAgent(view: AgentSettingsView, id: string): AgentSettingsBody {
  const agent = view.agents.find((item) => item.id === id);
  if (!agent) throw new Error("Agent 不存在，请刷新列表");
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

export function agentStatus(agent: LocalAgent): string {
  if (!agent.enabled) return "已禁用";
  if (!agent.installed) return "未发现安装";
  if (!agent.supported) return "暂不支持连接";
  if (agent.selected) return "用于论文问答";
  return "已安装，待验证";
}

export function agentProbeMessage(code: string | null): string {
  if (code === "budget_exceeded") return "今日模型额度已达上限。可以在模型设置中调整额度，或明天再试。";
  if (code?.includes("not_installed") || code?.includes("not_found") || code === "agent_unavailable") return "这个 Agent 当前无法连接。请确认已安装并刷新列表，再试一次。";
  if (code?.includes("unsupported")) return "这个 Agent 的问答接入尚未开放。可以先使用 API 模型。";
  if (code?.includes("disabled")) return "请先启用这个 Agent，再验证连接。";
  if (code?.includes("timeout")) return "连接验证等待过久。请确认 Agent 已登录并能正常回答，再试一次。";
  return "连接验证未通过。请先在本机打开这个 Agent，确认登录和模型可用，再重试。";
}

export interface AnswererClient {
  test: (agent: string) => Promise<AgentProbeResult>;
  save: (body: AgentSettingsBody) => Promise<AgentSettingsView>;
}

export async function chooseAnswerer(view: AgentSettingsView, id: string | null, client: AnswererClient): Promise<{ view: AgentSettingsView | null; message: string }> {
  if (id === null) return { view: await client.save(agentSettingsBody(view, null)), message: "论文问答已切回 API 模型。" };
  const agent = view.agents.find((item) => item.id === id);
  if (!agent || !canSelectAgent(agent)) return { view: null, message: "这个 Agent 现在不能用于问答，请到设置里查看。" };
  const result = await client.test(id);
  if (!result.ok) return { view: null, message: agentProbeMessage(result.code) };
  return { view: await client.save(agentSettingsBody(view, id)), message: `${agent.name} 连接验证成功，已用于论文问答。` };
}

/** 对话页直接切换已安装且启用的回答者、模型或思考强度，不每次阻塞跑连接测试。 */
export async function switchAnswerer(
  view: AgentSettingsView,
  next: {
    selected?: string | null;
    model?: string | null;
    reasoning_effort?: ReasoningEffort | null;
  },
  save: (body: AgentSettingsBody) => Promise<AgentSettingsView>,
): Promise<{ view: AgentSettingsView | null; message: string }> {
  const selected = "selected" in next ? (next.selected ?? null) : view.selected;
  if (selected === null) {
    return { view: await save(agentSettingsBody(view, null)), message: "论文问答已切回 API 模型。" };
  }
  const agent = view.agents.find((item) => item.id === selected);
  if (!agent || !canSelectAgent(agent)) {
    return { view: null, message: "这个 Agent 现在不能用于问答，请到设置里查看。" };
  }
  const switchingAgent = selected !== view.selected;
  const model = "model" in next ? next.model : switchingAgent ? null : (view.model ?? null);
  const effort =
    "reasoning_effort" in next
      ? next.reasoning_effort
      : switchingAgent
        ? null
        : (view.reasoning_effort ?? null);
  const updated = await save(
    agentSettingsBody(view, selected, { model, reasoning_effort: effort }),
  );
  const parts = [agent.name];
  if (updated.model) parts.push(updated.model);
  if (updated.reasoning_effort) parts.push(`思考${effortLabel(updated.reasoning_effort)}`);
  return { view: updated, message: `已切换为 ${parts.join(" · ")}` };
}
