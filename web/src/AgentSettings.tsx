import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import {
  agentStatus, canSelectAgent, chooseAnswerer, toggleAgent,
  type AgentSettingsBody, type AgentSettingsView, type LocalAgent,
} from "./localAgents";
import { Wait } from "./Wait";
import "./localAgents.css";

const MARKS: Record<string, string> = {
  claude: "✳",
  codex: "◎",
  pi: "π",
  antigravity: "A",
  hermes: "H",
  acp_codex: "◎",
  acp_claude: "✳",
  acp_dsh: "D",
};

function AgentMark({ agent }: { agent: LocalAgent }) {
  return <span className={`local-agent-mark local-agent-mark-${agent.id}`} aria-hidden="true">{MARKS[agent.id] ?? agent.name.slice(0, 1)}</span>;
}

export function LocalAgents({ onChanged }: { onChanged: () => void }) {
  const { ui, msg, t } = useI18n();
  const la = msg.settings.localAgents;
  const [view, setView] = useState<AgentSettingsView | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const reload = useCallback(async (refresh = false) => {
    setLoading(true);
    setMessage(null);
    try {
      const result = await api.agents(refresh);
      if (alive.current) { setView(result); setFailed(false); }
    } catch {
      if (alive.current) { setFailed(true); setMessage(la.loadFailed); }
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [la.loadFailed]);
  useEffect(() => { void reload(false); }, [reload]);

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
      const switched = view.selected === agent.id ? la.disabledSwitchedSuffix : "";
      await save(
        toggleAgent(view, agent.id, ui),
        agent.enabled
          ? t(la.disabledToast, { name: agent.name, switched })
          : t(la.enabledToast, { name: agent.name }),
      );
    } catch {
      if (alive.current) { setFailed(true); setMessage(la.saveConfirmFailed); }
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const choose = async (id: string | null) => {
    if (!view || busy || loading) return;
    setBusy(id ? `probe:${id}` : "api");
    setMessage(null);
    try {
      const result = await chooseAnswerer(view, id, { test: api.testAgent, save: api.saveAgents }, ui);
      if (!alive.current) return;
      setFailed(result.view === null);
      setMessage(result.message);
      if (result.view) { setView(result.view); onChanged(); }
    } catch {
      if (alive.current) { setFailed(true); setMessage(la.probeErrorGeneric); }
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  return (
    <section className="local-agents" aria-labelledby="local-agents-title">
      <h2 className="block-title" id="local-agents-title">{la.sectionTitle}</h2>
      <div className="group">
        <div className="setting">
          <div>
            <b>{la.heading}</b>
            <span className="d">{la.desc}</span>
          </div>
          <button className="ghost" onClick={() => void reload(true)} disabled={loading || !!busy}>{loading ? <Wait inButton timer={false}>{la.discoveringBtn}</Wait> : la.refreshBtn}</button>
        </div>
        {view && <>
          <div className="local-agent-api">
            <div><b>{la.apiModelTitle}</b><span className="d">{view.selected ? la.apiModelDescWhenSelected : la.apiModelDescWhenDefault}</span></div>
            <button className="ghost" onClick={() => void choose(null)} disabled={loading || !!busy || view.selected === null}>{busy === "api" ? <Wait inButton>{la.savingBtn}</Wait> : view.selected === null ? la.inUseBtn : la.switchToApiBtn}</button>
          </div>
          <ul className="local-agent-list" aria-label={la.listAria}>
            {view.agents.map((agent) => <li key={agent.id} className={`local-agent-row${agent.selected ? " is-selected" : ""}`}>
              <AgentMark agent={agent} />
              <div className="local-agent-info">
                <div className="local-agent-name"><b>{agent.name}</b><span className={agent.selected ? "local-agent-state is-selected" : "local-agent-state"}>{agentStatus(agent, ui)}</span></div>
                {agent.detail && <span className="d local-agent-detail">{agent.detail}</span>}
                {agent.version && <span className="local-agent-version">{agent.version}</span>}
              </div>
              <div className="local-agent-actions">
                <button className={agent.selected ? "ghost" : "primary"} disabled={loading || !!busy || !canSelectAgent(agent) || agent.selected} onClick={() => void choose(agent.id)}>
                  {busy === `probe:${agent.id}` ? <Wait inButton>{la.verifyingBtn}</Wait> : agent.selected ? la.inUseBtn : !agent.enabled ? la.statusDisabled : !agent.installed ? la.notInstalledBtn : !agent.supported ? la.unsupportedBtn : la.verifyAndUseBtn}
                </button>
                <label className="local-agent-toggle"><input type="checkbox" role="switch" aria-label={t(la.toggleAria, { name: agent.name })} checked={agent.enabled} disabled={loading || !!busy} onChange={() => void toggle(agent)} /><span>{agent.enabled ? la.enabledLabel : la.disabledLabel}</span></label>
              </div>
            </li>)}
          </ul>
          <p className="local-agent-footnote">{la.footnote}</p>
        </>}
        {message && <p className={`local-agent-message${failed ? " bad" : ""}`} role="status">{message}</p>}
      </div>
    </section>
  );
}
