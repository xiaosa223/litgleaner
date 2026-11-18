import assert from "node:assert/strict";
import { test } from "node:test";
import {
  agentProbeMessage, agentSettingsBody, agentStatus, canSelectAgent, chooseAnswerer, switchAnswerer, toggleAgent,
  type AgentSettingsBody, type AgentSettingsView, type LocalAgent,
} from "./localAgents.ts";

const claude: LocalAgent = {
  id: "claude", name: "Claude", installed: true, supported: true, enabled: true,
  selected: true, version: "2.0", detail: null,
};
const codex: LocalAgent = { ...claude, id: "codex", name: "Codex", selected: false, enabled: false };
const view = (): AgentSettingsView => ({ agents: [{ ...claude }, { ...codex }], selected: "claude" });

test("禁用当前 Agent 同时撤销选择，并保留其他禁用项", () => {
  const before = view();
  const result = toggleAgent(before, "claude");
  assert.equal(result.selected, null);
  assert.deepEqual(new Set(result.disabled), new Set(["codex", "claude"]));
  assert.equal(before.selected, "claude");
  assert.equal(before.agents[0].enabled, true);
});

test("启用另一个 Agent 不抢占当前问答提供方", () => {
  assert.deepEqual(toggleAgent(view(), "codex"), { selected: "claude", disabled: [] });
});

test("切回 API 和切换 Agent 都保留禁用偏好", () => {
  assert.deepEqual(agentSettingsBody(view(), null), { selected: null, disabled: ["codex"] });
  assert.deepEqual(agentSettingsBody(view()), { selected: "claude", disabled: ["codex"] });
});

test("只有已安装、支持接入且启用的 Agent 能验证并使用", () => {
  assert.equal(canSelectAgent(claude), true);
  for (const partial of [{ enabled: false }, { installed: false }, { supported: false }]) {
    assert.equal(canSelectAgent({ ...claude, ...partial }), false);
  }
});

test("显示安装和连接状态，不把发现 CLI 当作真实问答可用", () => {
  assert.equal(agentStatus({ ...claude, selected: false }), "已安装，待验证");
  assert.equal(agentStatus({ ...claude, installed: false }), "未发现安装");
  assert.equal(agentStatus({ ...claude, supported: false }), "暂不支持连接");
  assert.equal(agentStatus({ ...claude, enabled: false }), "已禁用");
  assert.equal(agentStatus(claude), "用于论文问答");
});

test("探测错误转换为用户能执行的下一步，不回显原始错误", () => {
  assert.match(agentProbeMessage("agent_unavailable"), /刷新列表/);
  assert.match(agentProbeMessage("agent_disabled"), /先启用/);
  assert.match(agentProbeMessage("agent_timeout"), /等待过久/);
  assert.match(agentProbeMessage("agent_test_failed"), /确认登录和模型可用/);
  assert.match(agentProbeMessage("budget_exceeded"), /今日模型额度已达上限/);
  assert.doesNotMatch(agentProbeMessage("secret CLI log"), /secret/);
});

test("过期的 Agent 标识不会误改其他设置", () => {
  assert.throws(() => toggleAgent(view(), "unknown"), /刷新列表/);
});

test("选回答者：本机 Agent 先验证再保存，验证失败不保存；选 API 直接保存", async () => {
  const view: AgentSettingsView = { agents: [{ ...claude, selected: false }, { ...codex, enabled: true }], selected: null };
  const saved: unknown[] = [];
  const client = {
    test: async (id: string) => ({ ok: id === "codex", code: id === "codex" ? null : "agent_timeout" }),
    save: async (body: unknown) => { saved.push(body); return { ...view, selected: (body as { selected: string | null }).selected }; },
  };
  const ok = await chooseAnswerer(view, "codex", client);
  assert.equal(ok.view?.selected, "codex");
  assert.equal(ok.message, "Codex 连接验证成功，已用于论文问答。");
  const bad = await chooseAnswerer(view, "claude", client);
  assert.equal(bad.view, null);
  assert.match(bad.message, /等待过久/);
  const back = await chooseAnswerer({ ...view, selected: "codex" }, null, client);
  assert.equal(back.view?.selected, null);
  assert.equal(saved.length, 2);
});

test("问答栏快速切换：直接保存 Agent、模型与思考强度，不每次触发慢连接探测", async () => {
  const initial: AgentSettingsView = {
    agents: [{ ...claude, selected: false }, { ...codex, enabled: true }],
    selected: null,
  };
  const saved: AgentSettingsBody[] = [];
  const save = async (body: AgentSettingsBody): Promise<AgentSettingsView> => {
    saved.push(body);
    return {
      ...initial,
      selected: body.selected,
      model: body.model ?? null,
      reasoning_effort: body.reasoning_effort ?? null,
    };
  };
  const first = await switchAnswerer(initial, { selected: "codex" }, save);
  assert.equal(first.view?.selected, "codex");
  assert.equal(first.message, "已切换为 Codex");
  const withModel = await switchAnswerer(first.view!, { model: "gpt-5.4" }, save);
  assert.equal(withModel.view?.model, "gpt-5.4");
  assert.equal(withModel.message, "已切换为 Codex · gpt-5.4");
  const withEffort = await switchAnswerer(withModel.view!, { reasoning_effort: "high" }, save);
  assert.equal(withEffort.view?.model, "gpt-5.4");
  assert.equal(withEffort.view?.reasoning_effort, "high");
  assert.equal(withEffort.message, "已切换为 Codex · gpt-5.4 · 思考高");
});
