import { Check, Download, FileText, Filter, Flag, Gauge, Scale, Search, Sparkles, type LucideIcon } from "lucide-react";
import "./surveyFlow.css";
import { surveyDoing, surveySteps, type SurveyStep } from "./surveySteps";
import type { SurveyStatus } from "./topicView";
import { useRolling } from "./useMotion";
import { Wait } from "./Wait";

const ICONS: Record<string, LucideIcon> = {
  collect: Search, triage: Filter, acquire: Download, parse: FileText,
  extract: Sparkles, assess: Scale, score: Gauge, finish: Flag,
};

function Step({ step }: { step: SurveyStep }) {
  const Icon = step.state === "done" ? Check : ICONS[step.key] ?? Flag;
  const count = step.total === 0 ? "" : step.state === "active" && step.key !== "collect" ? `${step.done}/${step.total}` : `${step.total} 篇`;
  return (
    <li className={`sflow-step ${step.state}`} title={step.hint} aria-current={step.state === "active" ? "step" : undefined}>
      <span className="sflow-node"><Icon size={15} aria-hidden /></span>
      <span className="sflow-label">{step.label}</span>
      <span className="sflow-count">{count}{step.dead > 0 && <em>{step.dead} 篇失败</em>}</span>
    </li>
  );
}

function ActiveBar({ step }: { step: SurveyStep }) {
  const done = useRolling(step.done);
  if (step.total === 0 || step.key === "collect") return <div className="sflow-bar indeterminate"><i /></div>;
  return (
    <div className="sflow-bar" role="progressbar" aria-valuemin={0} aria-valuemax={step.total} aria-valuenow={step.done} aria-label={`${step.label}进度`}>
      <i style={{ width: `${Math.min(100, (done / step.total) * 100)}%` }} />
    </div>
  );
}

export function SurveyFlow({ run, note }: { run: SurveyStatus | null; note: string }) {
  const progress = run?.progress ?? null;
  const steps = progress ? surveySteps(progress) : null;
  const active = steps?.find((s) => s.state === "active") ?? null;
  return (
    <section className="pcard sflow" aria-label="调研进度">
      <div className="sflow-head">
        <b><Wait noRole>调研进行中</Wait></b>
        {progress && <span className="sflow-round">第 {progress.iteration} / {progress.rounds} 轮</span>}
      </div>
      {steps && <ol className="sflow-steps">{steps.map((step) => <Step key={step.key} step={step} />)}</ol>}
      {steps && active && (
        <div className="sflow-now">
          <ActiveBar step={active} />
          <div className="sflow-doing" role="status">
            {surveyDoing(steps)}{active.total > 0 && active.key !== "collect" ? `：${active.done} / ${active.total} 篇` : "…"}
          </div>
        </div>
      )}
      <div className="pcard-by">{note}</div>
    </section>
  );
}
