import { Pause, Play, SkipBack, SkipForward, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useState } from "react";
import { api, missingModel, type PrinciplePageView, type PrincipleStepView } from "./api";
import { costHint } from "./guidance";
import { useModelSetup } from "./ModelSetup";
import type { Quote } from "./guidance";
import { AuthorQuote, ModelText, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

function SvgPlayer({ steps, onJump }: { steps: PrincipleStepView[]; onJump: (quote: Quote) => void }) {
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  useEffect(() => {
    if (!playing || steps.length <= 1) return;
    const timer = window.setInterval(() => setIdx((n) => (n + 1) % steps.length), 2400);
    return () => window.clearInterval(timer);
  }, [playing, steps.length]);

  const safeIdx = Math.min(idx, Math.max(0, steps.length - 1));
  const step = steps[safeIdx];
  if (!step) return null;
  const width = 320;
  const count = Math.max(1, steps.length);
  const gap = (width - 40) / Math.max(1, count - 1);

  return (
    <div className={`principle-player${zoomed ? " zoomed" : ""}`}>
      <svg className="principle-svg" viewBox={`0 0 ${width} 120`} role="img" aria-label={step.title}>
        <line x1="20" y1="30" x2={width - 20} y2="30" stroke="var(--line)" strokeWidth="2" />
        {steps.map((s, i) => {
          const cx = count === 1 ? width / 2 : 20 + i * gap;
          const active = i === safeIdx;
          return (
            <g key={s.step_index} style={{ cursor: "pointer" }} onClick={() => setIdx(i)}>
              <circle cx={cx} cy={30} r={active ? 11 : 8} fill={active ? "var(--accent)" : "var(--surface-2)"} stroke="var(--line)" strokeWidth="1.5" />
              <text x={cx} y={34} textAnchor="middle" fontSize="10" fill={active ? "var(--on-primary)" : "var(--text)"}>{i + 1}</text>
            </g>
          );
        })}
        <rect x="10" y="50" width={width - 20} height="62" rx="8" fill="var(--fill)" />
        <text x="20" y="70" fontSize="12" fontWeight="600" fill="var(--text)">{step.title.slice(0, 32)}</text>
        {step.formula && <text x="20" y="90" fontSize="11" fontFamily="monospace" fill="var(--accent)">{step.formula.slice(0, 42)}</text>}
        <text x="20" y="104" fontSize="10" fill="var(--muted)">{step.values.slice(0, 3).map((v) => `${v.label}=${v.value}`).join(" · ").slice(0, 48)}</text>
      </svg>
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        <button type="button" className="iconx" aria-label="上一步" onClick={() => setIdx((n) => (n - 1 + steps.length) % steps.length)}><SkipBack size={14} /></button>
        <button type="button" className="iconx" aria-label={playing ? "暂停" : "播放"} onClick={() => setPlaying((p) => !p)}>{playing ? <Pause size={14} /> : <Play size={14} />}</button>
        <button type="button" className="iconx" aria-label="下一步" onClick={() => setIdx((n) => (n + 1) % steps.length)}><SkipForward size={14} /></button>
        <span className="tag" style={{ marginLeft: 4 }}>{safeIdx + 1} / {steps.length}</span>
        <button type="button" className="iconx" style={{ marginLeft: "auto" }} aria-label={zoomed ? "缩小" : "放大"} onClick={() => setZoomed((z) => !z)}>{zoomed ? <ZoomOut size={14} /> : <ZoomIn size={14} />}</button>
      </div>
      <div style={{ marginTop: 6 }}><ModelText text={step.caption} /></div>
      {step.quote && (
        <AuthorQuote
          quote={step.quote}
          page={step.page}
          label={step.verified ? "原文 · 已核验" : "原文对照"}
          onJump={step.page !== null ? () => onJump({ quote: step.quote, page: step.page! }) : undefined}
        />
      )}
    </div>
  );
}

export function PrincipleBox({ paperId, canAsk, onJump }: {
  paperId: string; canAsk: boolean; onJump: (quote: Quote) => void;
}) {
  const toast = useToast();
  const requireModel = useModelSetup();
  const [state, reload] = useAsync(() => api.principle(paperId), [paperId]);
  const [busy, setBusy] = useState(false);

  if (!canAsk) return null;
  if (state.state !== "ready") return null;

  const data: PrinciplePageView = state.data;

  const enable = async () => {
    setBusy(true);
    try {
      await api.savePrincipleSetting(true);
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : "开启失败");
    } finally {
      setBusy(false);
    }
  };

  const generate = async (mode: "code" | "image_gif") => {
    setBusy(true);
    try {
      await api.generatePrinciple(paperId, { plan_hash: data.plan_hash, mode });
      reload();
    } catch (error) {
      const task = missingModel(error);
      if (task !== null) requireModel(task || "guide", () => void generate(mode));
      else toast(error instanceof Error ? error.message : "生成失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="sec principle-box">
      <h4>原理解说动画</h4>
      {!data.enabled ? (
        <div className="step">
          <div className="tag">实验功能（默认关闭）：可生成可交互分步 SVG 原理图解，或结合图片生成服务生成 GIF 动图。</div>
          <button type="button" className="ghost sm" style={{ marginTop: 8 }} disabled={busy} onClick={() => void enable()}>
            {busy ? <Wait inButton>开启中…</Wait> : "开启原理解说动画"}
          </button>
        </div>
      ) : data.cached ? (
        <div className="step">
          <div style={{ fontWeight: 600, fontSize: 13 }}>{data.cached.title}</div>
          <p className="tag" style={{ margin: "4px 0 8px" }}>{data.cached.summary}</p>
          {data.cached.mode === "image_gif" && (
            <div className="principle-warn" role="alert">
              AI 生成动图，图中文字和数值未经核验，以原文为准
            </div>
          )}
          {data.cached.mode === "image_gif" && data.cached.gif_url && (
            <img src={data.cached.gif_url} alt={data.cached.title} style={{ width: "100%", borderRadius: 8, margin: "8px 0" }} />
          )}
          <SvgPlayer steps={data.cached.steps} onJump={onJump} />
        </div>
      ) : (
        <div className="step">
          <div className="tag">{costHint(data.estimated_cost_usd)}</div>
          <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
            <button type="button" className="ghost sm" disabled={busy} onClick={() => void generate("code")}>
              {busy ? <Wait inButton>生成中…</Wait> : "生成交互步骤图"}
            </button>
            <button type="button" className="ghost sm" disabled={busy} onClick={() => void generate("image_gif")}>
              {busy ? <Wait inButton>生成中…</Wait> : "生成原理 GIF"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
