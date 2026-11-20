import { useQueryField } from "./router";
import { Check, Download, FileText, Filter, Flag, Gauge, Scale, Search, Sparkles, type LucideIcon } from "lucide-react";
import { useMemo, useState, type CSSProperties } from "react";
import "./surveyFlow.css";
import { papersInProgress, previewedScene, queuedScene, searchingScene, stageScene, COLUMNS, GATES } from "./surveyScene";
import { SurveyStage, type StageLayout } from "./SurveyStage";
import { AttentionCard, FulltextBar, PaperFlow } from "./SurveyPaperFlow";
import type { PaperFilter } from "./surveyPapers";
import { searchingSteps, surveyDoing, surveySteps, type SurveyProgress, type SurveyStep } from "./surveySteps";
import { jobText, type SurveyStatus } from "./topicView";
import { useRolling } from "./useMotion";
import { Wait } from "./Wait";

export type SurveyFlowState =
  | { kind: "searching" }
  | { kind: "previewed"; candidates: number }
  | { kind: "running"; run: SurveyStatus | null };

const ICONS: Record<string, LucideIcon> = {
  collect: Search, triage: Filter, acquire: Download, parse: FileText,
  extract: Sparkles, assess: Scale, score: Gauge, finish: Flag,
};

const PAPER_STAGES = new Set(["triage", "acquire", "parse", "extract", "assess", "score"]);

function Step({ step, picked, onPick }: { step: SurveyStep; picked: boolean; onPick: ((key: string) => void) | null }) {
  const Icon = step.state === "done" ? Check : ICONS[step.key] ?? Flag;
  const count = step.total === 0 ? "" : step.state === "active" && step.key !== "collect" ? `${step.done}/${step.total}` : `${step.total} 篇`;
  const body = <><span className="sflow-label"><Icon size={14} aria-hidden />{step.label}</span>
    <span className="sflow-count">{count}{step.dead > 0 && <em>{step.dead} 篇失败</em>}</span></>;
  const pickable = onPick && PAPER_STAGES.has(step.key);
  return (
    <li className={`sflow-step ${step.state}${picked ? " picked" : ""}`} title={step.hint} aria-current={step.state === "active" ? "step" : undefined}>
      {pickable ? <button aria-pressed={picked} title="只看停在这一步的论文" onClick={() => onPick(picked ? "all" : step.key)}>{body}</button> : body}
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

function runningStatus(steps: SurveyStep[], progress: SurveyProgress): string {
  const active = steps.find((s) => s.state === "active");
  if (!active || active.total === 0 || active.key === "collect") return `${surveyDoing(steps)}…`;
  const together = papersInProgress(progress);
  return `${surveyDoing(steps)}：${active.done} / ${active.total} 篇${together > 1 ? `，${together} 篇同时处理` : ""}`;
}

const BACKGROUND_NOTE = `${jobText("pending", null)}新论文会陆续出现在“每日推荐”和“阅读路线”里。`;

function describe(state: SurveyFlowState) {
  if (state.kind === "searching") {
    return {
      steps: searchingSteps(null), scene: searchingScene(), round: null,
      status: "正在向各个学术来源检索候选论文，可能要一两分钟…",
      note: "这一步只请求来源，不调用模型、不产生费用。检索完会先告诉你找到多少篇、大概花多少钱，确认后才开始。",
    };
  }
  if (state.kind === "previewed") {
    return {
      steps: searchingSteps(state.candidates), scene: previewedScene(state.candidates), round: null,
      status: `检索完成，找到 ${state.candidates} 篇候选论文。`,
      note: "确认篇数和预计费用后才会调用模型。",
    };
  }
  const progress = state.run?.progress ?? null;
  if (!progress) return { steps: null, scene: queuedScene(), round: null, status: "调研已排队，正在准备…", note: BACKGROUND_NOTE };
  const steps = surveySteps(progress);
  const scene = stageScene(progress);
  return {
    steps, scene, round: `第 ${progress.iteration} / ${progress.rounds} 轮`,
    status: runningStatus(steps, progress),
    note: scene.papersPerCard > 1 ? `${BACKGROUND_NOTE}图中每张卡片代表约 ${scene.papersPerCard} 篇。` : BACKGROUND_NOTE,
  };
}

const TITLES: Record<SurveyFlowState["kind"], string> = { searching: "正在检索来源", previewed: "检索完成，等待确认", running: "调研进行中" };

export function SurveyFlow({ state, topicId }: { state: SurveyFlowState; topicId: string }) {
  const [layout, setLayout] = useState<StageLayout>({ compact: false, failure: null, columnPx: null });
  const [filter, setFilter] = useQueryField<PaperFilter>("stage", "all", undefined, "push");
  const progress = state.kind === "running" ? state.run?.progress ?? null : null;
  const candidates = state.kind === "previewed" ? state.candidates : null;
  const view = useMemo(() => describe(state), [state.kind, progress, candidates]);
  const activeIndex = view.steps?.findIndex((s) => s.state === "active") ?? -1;
  const papers = progress?.papers ?? [];
  const fetching = papers.find((p) => p.stage === "acquire" && p.state === "running") ?? null;
  const runId = state.kind === "running" ? state.run?.run_id ?? null : null;
  const active = view.steps?.[activeIndex] ?? null;
  const columns = layout.columnPx === null ? undefined : ({ "--sflow-col": `${layout.columnPx}px` } as CSSProperties);
  return (
    <section className={`pcard sflow${layout.compact ? " compact" : ""}`} aria-label="调研进度">
      <div className="sflow-head">
        <b>{state.kind === "previewed" ? TITLES.previewed : <Wait noRole timer={state.kind === "searching"}>{TITLES[state.kind]}</Wait>}</b>
        {view.round && <span className="sflow-round">{view.round}</span>}
      </div>
      {runId && <AttentionCard items={progress?.attention ?? []} topicId={topicId} runId={runId} />}
      <SurveyStage scene={view.scene} focusColumn={Math.min(GATES, Math.max(1, activeIndex))} onLayout={setLayout} />
      {view.steps && (
        <ol className="sflow-steps" style={columns}>
          {view.steps.slice(0, COLUMNS).map((step) => (
            <Step key={step.key} step={step} picked={filter === step.key} onPick={papers.length ? setFilter : null} />
          ))}
        </ol>
      )}
      <div className="sflow-now">
        {active && layout.failure && <ActiveBar step={active} />}
        <div className="sflow-doing" role="status">{view.status}</div>
        {layout.failure === "load" && (
          <div className="pcard-by">
            3D 舞台加载失败。<button type="button" className="ghost sm" onClick={() => window.location.reload()}>刷新页面</button>
          </div>
        )}
      </div>
      <FulltextBar counts={progress?.fulltext ?? []} active={fetching} />
      <PaperFlow papers={papers} filter={filter} onFilter={setFilter} />
      <div className="pcard-by">{view.note}</div>
    </section>
  );
}
