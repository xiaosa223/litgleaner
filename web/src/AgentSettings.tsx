import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import {
  agentProbeMessage, agentSettingsBody, agentStatus, canSelectAgent, toggleAgent,
  type AgentSettingsBody, type AgentSettingsView, type LocalAgent,
} from "./localAgents";
import { Wait } from "./Wait";
import "./localAgents.css";

const MARKS: Record<string, string> = { claude: "✳", codex: "◎", pi: "π", antigravity: "A", hermes: "H" };

function AgentMark({ agent }: { agent: LocalAgent }) {
  return <span className={`local-agent-mark local-agent-mark-${agent.id}`} aria-hidden="true">{MARKS[agent.id] ?? agent.name.slice(0, 1)}</span>;
}

export function LocalAgents({ onChanged }: { onChanged: () => void }) {
  const [view, setView] = useState<AgentSettingsView | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const reload = useCallback(async () => {
    setLoading(true);
    setMessage(null);
    try {
      const result = await api.agents();
      if (alive.current) { setView(result); setFailed(false); }
    } catch {
      if (alive.current) { setFailed(true); setMessage("暂时无法读取本机 Agent，请稍后刷新。原有问答设置已保留。"); }
    } finally {
      if (alive.current) setLoading(false);
    }
  }, []);
  useEffect(() => { void reload(); }, [reload]);

  const save = async (body: AgentSettingsBody, text: string) => {
    const result = await api.saveAgents(body);
    if (alive.current) {
      setView(result);
      setFailed(false);
      setMessage(text);
      onChanged();
    }
  };

  const toggle = async (agent: LocalAgent) => {
    if (!view || busy || loading) return;
    setBusy(`toggle:${agent.id}`);
    setMessage(null);
    try {
      await save(toggleAgent(view, agent.id), agent.enabled
        ? `${agent.name} 已禁用${view.selected === agent.id ? "，论文问答已切回 API 模型" : ""}。`
        : `${agent.name} 已启用，可以验证连接后用于问答。`);
    } catch {
      if (alive.current) { setFailed(true); setMessage("暂时无法确认保存结果，请刷新列表查看当前设置。"); }
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const select = async (agent: LocalAgent) => {
    if (!view || busy || loading || !canSelectAgent(agent)) return;
    setBusy(`probe:${agent.id}`);
    setMessage(null);
    try {
      const result = await api.testAgent(agent.id);
      if (!alive.current) return;
      if (!result.ok) {
        setFailed(true);
        setMessage(agentProbeMessage(result.code));
        return;
      }
      await save(agentSettingsBody(view, agent.id), `${agent.name} 连接验证成功，已用于论文问答。`);
    } catch {
      if (alive.current) { setFailed(true); setMessage("暂时无法完成连接，请刷新列表确认当前设置，并检查 Agent 是否已登录。"); }
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const useApi = async () => {
    if (!view || busy || loading) return;
    setBusy("api");
    setMessage(null);
    try { await save(agentSettingsBody(view, null), "论文问答已切回 API 模型。"); }
    catch { if (alive.current) { setFailed(true); setMessage("暂时无法确认保存结果，请刷新列表查看当前设置。"); } }
    finally { if (alive.current) setBusy(null); }
  };

  return (
    <section className="local-agents" aria-labelledby="local-agents-title">
      <h2 className="block-title" id="local-agents-title">本机 Agent</h2>
      <div className="group">
        <div className="setting">
          <div>
            <b>用熟悉的 Agent 读论文</b>
            <span className="d">自动发现运行领读器的这台电脑上的 Agent。问答时会提供当前论文、相关论文与记忆库中的笔记，沿用 Agent 的登录和模型额度。</span>
          </div>
          <button className="ghost" onClick={() => void reload()} disabled={loading || !!busy}>{loading ? <Wait inButton timer={false}>发现中</Wait> : "刷新列表"}</button>
        </div>
        {view && <>
          <div className="local-agent-api">
            <div><b>API 模型</b><span className="d">{view.selected ? "翻译、导读和后台处理继续使用 API 模型。" : "论文问答使用模型设置中的 API；未配置时可在上方添加。"}</span></div>
            <button className="ghost" onClick={() => void useApi()} disabled={loading || !!busy || view.selected === null}>{busy === "api" ? <Wait inButton>保存中</Wait> : view.selected === null ? "当前使用" : "切回 API"}</button>
          </div>
          <ul className="local-agent-list" aria-label="发现的本机 Agent">
            {view.agents.map((agent) => <li key={agent.id} className={`local-agent-row${agent.selected ? " is-selected" : ""}`}>
              <AgentMark agent={agent} />
              <div className="local-agent-info">
                <div className="local-agent-name"><b>{agent.name}</b><span className={agent.selected ? "local-agent-state is-selected" : "local-agent-state"}>{agentStatus(agent)}</span></div>
                {agent.detail && <span className="d local-agent-detail">{agent.detail}</span>}
                {agent.version && <span className="local-agent-version">{agent.version}</span>}
              </div>
              <div className="local-agent-actions">
                <button className={agent.selected ? "ghost" : "primary"} disabled={loading || !!busy || !canSelectAgent(agent) || agent.selected} onClick={() => void select(agent)}>
                  {busy === `probe:${agent.id}` ? <Wait inButton>验证中</Wait> : agent.selected ? "当前使用" : !agent.enabled ? "已禁用" : !agent.installed ? "未安装" : !agent.supported ? "暂不支持" : "验证并使用"}
                </button>
                <label className="local-agent-toggle"><input type="checkbox" role="switch" aria-label={`启用 ${agent.name}`} checked={agent.enabled} disabled={loading || !!busy} onChange={() => void toggle(agent)} /><span>{agent.enabled ? "启用" : "禁用"}</span></label>
              </div>
            </li>)}
          </ul>
          <p className="local-agent-footnote">只用于边读边问。点击“验证并使用”会发送一次简短测试请求，使用 Agent 自身的额度。</p>
        </>}
        {message && <p className={`local-agent-message${failed ? " bad" : ""}`} role="status">{message}</p>}
      </div>
    </section>
  );
}
