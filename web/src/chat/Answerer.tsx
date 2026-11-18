import { Check, ChevronDown, Cpu } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import {
  canSelectAgent,
  EFFORT_OPTIONS,
  effortLabel,
  switchAnswerer,
  type AgentSettingsView,
  type ReasoningEffort,
} from "../localAgents";
import { navigate, paths } from "../router";
import { useToast } from "../ui";
import { Wait } from "../Wait";

const DEFAULT_MODELS: Record<string, string[]> = {
  codex: ["gpt-5.4", "gpt-5.3-codex", "gpt-5.2-codex", "gpt-5.1-codex-max", "gpt-5.1-codex-mini", "o3", "o4-mini"],
  claude: ["claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5", "sonnet", "opus", "haiku"],
};

export function answererName(view: AgentSettingsView | null): string | null {
  if (!view) return null;
  return view.agents.find((agent) => agent.id === view.selected)?.name ?? null;
}

export function answererSummary(view: AgentSettingsView | null): string {
  const name = answererName(view);
  if (!view || !name) return "API 模型";
  const parts = [name];
  if (view.model) parts.push(view.model);
  if (view.reasoning_effort) parts.push(effortLabel(view.reasoning_effort));
  return parts.join(" · ");
}

export function useAnswerer() {
  const [view, setView] = useState<AgentSettingsView | null>(null);
  useEffect(() => { api.agents().then(setView, () => setView(null)); }, []);
  return { view, setView, name: answererName(view) };
}

export function AnswererPicker({ view, onView }: { view: AgentSettingsView | null; onView: (view: AgentSettingsView) => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [customModel, setCustomModel] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const toast = useToast();
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => !root.current?.contains(event.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);
  if (!view) return null;
  const activeAgent = view.agents.find((agent) => agent.id === view.selected) ?? null;
  const presetModels = activeAgent
    ? [...new Set([...(activeAgent.models ?? []), ...(DEFAULT_MODELS[activeAgent.id] ?? []), ...(view.model ? [view.model] : [])])]
    : [];

  const apply = async (
    next: { selected?: string | null; model?: string | null; reasoning_effort?: ReasoningEffort | null },
    busyKey: string,
    closeAfter = false,
  ) => {
    setBusy(busyKey);
    try {
      const result = await switchAnswerer(view, next, api.saveAgents);
      toast(result.message);
      if (result.view) {
        onView(result.view);
        if (closeAfter) setOpen(false);
      }
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "切换失败");
    } finally {
      setBusy(null);
    }
  };

  const usable = view.agents.filter(canSelectAgent);
  return (
    <div className="chat-who menu-root" ref={root}>
      <button aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} title={`回答设置：${answererSummary(view)}`}>
        <Cpu size={13} aria-hidden />
        <span className="chat-who-label">{answererSummary(view)}</span>
        <ChevronDown size={12} aria-hidden />
      </button>
      {open && (
        <div className="menu chat-who-menu" role="menu">
          <div className="chat-who-sec">回答方式</div>
          {usable.map((agent) => (
            <button key={agent.id} role="menuitemradio" aria-checked={view.selected === agent.id} className="menu-item"
              disabled={busy !== null} onClick={() => view.selected !== agent.id && void apply({ selected: agent.id }, agent.id)}>
              {busy === agent.id ? <Wait inButton>切换中</Wait> : agent.name}{view.selected === agent.id && <Check size={14} aria-hidden />}
            </button>
          ))}
          <button role="menuitemradio" aria-checked={view.selected === null} className="menu-item" disabled={busy !== null}
            onClick={() => view.selected !== null && void apply({ selected: null }, "api", true)}>
            {busy === "api" ? <Wait inButton>切换中</Wait> : "API 模型"}{view.selected === null && <Check size={14} aria-hidden />}
          </button>
          {activeAgent && (
            <div className="chat-who-controls">
              <label className="chat-who-field">
                <span>模型</span>
                <select
                  className="pick"
                  aria-label="Agent 模型"
                  disabled={busy !== null}
                  value={view.model ?? ""}
                  onChange={(e) => void apply({ model: e.target.value || null }, "model")}
                >
                  <option value="">{activeAgent.default_model ? `默认 (${activeAgent.default_model})` : "默认模型"}</option>
                  {presetModels.map((model) => (
                    <option key={model} value={model}>{model}</option>
                  ))}
                </select>
              </label>
              <div className="chat-who-custom">
                <input
                  className="field"
                  aria-label="自定义模型名称"
                  placeholder="或输入其他模型名，回车应用"
                  value={customModel}
                  disabled={busy !== null}
                  onChange={(e) => setCustomModel(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && customModel.trim()) {
                      e.preventDefault();
                      const target = customModel.trim();
                      setCustomModel("");
                      void apply({ model: target }, "model");
                    }
                  }}
                />
              </div>
              <div className="chat-who-field">
                <span>思考强度</span>
                <div className="seg chat-effort-seg" role="group" aria-label="思考强度">
                  {EFFORT_OPTIONS.map((item) => {
                    const checked = (view.reasoning_effort ?? null) === item.value;
                    return (
                      <button
                        key={item.value ?? "default"}
                        type="button"
                        aria-pressed={checked}
                        disabled={busy !== null}
                        onClick={() => !checked && void apply({ reasoning_effort: item.value }, "effort")}
                      >
                        {item.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
          <div className="menu-foot">切换后对新提问立即生效。<button className="linkbtn" onClick={() => navigate(paths.settings)}>管理 Agent…</button></div>
        </div>
      )}
    </div>
  );
}
