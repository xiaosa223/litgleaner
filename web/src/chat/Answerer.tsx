import { Check, ChevronDown, Cpu } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { canSelectAgent, chooseAnswerer, type AgentSettingsView } from "../localAgents";
import { navigate, paths } from "../router";
import { useToast } from "../ui";
import { Wait } from "../Wait";

export function answererName(view: AgentSettingsView | null): string | null {
  if (!view) return null;
  return view.agents.find((agent) => agent.id === view.selected)?.name ?? null;
}

export function useAnswerer() {
  const [view, setView] = useState<AgentSettingsView | null>(null);
  useEffect(() => { api.agents().then(setView, () => setView(null)); }, []);
  return { view, setView, name: answererName(view) };
}

export function AnswererPicker({ view, onView }: { view: AgentSettingsView | null; onView: (view: AgentSettingsView) => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const toast = useToast();
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => !root.current?.contains(event.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);
  if (!view) return null;
  const choose = async (id: string | null) => {
    setBusy(id ?? "api");
    try {
      const result = await chooseAnswerer(view, id, { test: api.testAgent, save: api.saveAgents });
      toast(result.message);
      if (result.view) { onView(result.view); setOpen(false); }
    } catch (cause) { toast(cause instanceof Error ? cause.message : "切换失败"); }
    finally { setBusy(null); }
  };
  const usable = view.agents.filter(canSelectAgent);
  return (
    <div className="chat-who menu-root" ref={root}>
      <button aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} title="谁来回答">
        <Cpu size={13} aria-hidden />{answererName(view) ?? "API 模型"}<ChevronDown size={12} aria-hidden />
      </button>
      {open && (
        <div className="menu" role="menu">
          {usable.map((agent) => (
            <button key={agent.id} role="menuitemradio" aria-checked={view.selected === agent.id} className="menu-item"
              disabled={busy !== null} onClick={() => view.selected !== agent.id && void choose(agent.id)}>
              {busy === agent.id ? <Wait inButton>验证中</Wait> : agent.name}{view.selected === agent.id && <Check size={14} aria-hidden />}
            </button>
          ))}
          <button role="menuitemradio" aria-checked={view.selected === null} className="menu-item" disabled={busy !== null}
            onClick={() => view.selected !== null && void choose(null)}>
            {busy === "api" ? <Wait inButton>保存中</Wait> : "API 模型"}{view.selected === null && <Check size={14} aria-hidden />}
          </button>
          <div className="menu-foot">换成本机 Agent 时会先发一次简短测试请求，使用它自身的额度。<button className="linkbtn" onClick={() => navigate(paths.settings)}>管理…</button></div>
        </div>
      )}
    </div>
  );
}
