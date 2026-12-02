import { useQueryField } from "./router";
import { Check, Download, FileText, Filter, Flag, Gauge, Scale, Search, Sparkles, type LucideIcon } from "lucide-react";
import { useMemo, useState, type CSSProperties } from "react";
import { formatMessage, MESSAGES, useI18n, type UILanguage } from "./i18n";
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
  const { msg, t } = useI18n();
  const f = msg.survey.flow;
  const Icon = step.state === "done" ? Check : ICONS[step.key] ?? Flag;
  const count = step.total === 0
    ? ""
    : step.state === "active" && step.key !== "collect"
      ? t(f.stepFraction, { done: step.done, total: step.total })
      : t(f.stepCountPapers, { total: step.total });
  const body = (
    <>
      <span className="sflow-label"><Icon size={14} aria-hidden />{step.label}</span>
      <span className="sflow-count">{count}{step.dead > 0 && <em>{t(f.stepFailedCount, { n: step.dead })}</em>}</span>
    </>
  );
  const pickable = onPick && PAPER_STAGES.has(step.key);
  return (
    <li className={`sflow-step ${step.state}${picked ? " picked" : ""}`} title={step.hint} aria-current={step.state === "active" ? "step" : undefined}>
      {pickable ? <button aria-pressed={picked} title={f.filterStepTitle} onClick={() => onPick(picked ? "all" : step.key)}>{body}</button> : body}
    </li>
  );
}

function ActiveBar({ step }: { step: SurveyStep }) {
  const { msg, t } = useI18n();
  const done = useRolling(step.done);
  if (step.total === 0 || step.key === "collect") return <div className="sflow-bar indeterminate"><i /></div>;
  return (
    <div className="sflow-bar" role="progressbar" aria-valuemin={0} aria-valuemax={step.total} aria-valuenow={step.done} aria-label={t(msg.survey.flow.stepProgressAria, { label: step.label })}>
      <i style={{ width: `${Math.min(100, (done / step.total) * 100)}%` }} />
    </div>
  );
}

function runningStatus(steps: SurveyStep[], progress: SurveyProgress, ui: UILanguage): string {
  const f = MESSAGES[ui].survey.flow;
  const active = steps.find((s) => s.state === "active");
  const doing = surveyDoing(steps, ui);
  if (!active || active.total === 0 || active.key === "collect") return formatMessage(f.doingFallback, { doing });
  const together = papersInProgress(progress);
  return formatMessage(f.runningCount, {
    doing,
    done: active.done,
    total: active.total,
    concurrent: together > 1 ? formatMessage(f.concurrentSuffix, { n: together }) : "",
  });
}

function describe(state: SurveyFlowState, ui: UILanguage) {
  const f = MESSAGES[ui].survey.flow;
  const backgroundNote = formatMessage(f.backgroundNote, { jobText: jobText("pending", null, ui) });
  if (state.kind === "searching") {
    return {
      steps: searchingSteps(null, ui), scene: searchingScene(), round: null,
      status: f.searchingStatus,
      note: f.searchingNote,
    };
  }
  if (state.kind === "previewed") {
    return {
      steps: searchingSteps(state.candidates, ui), scene: previewedScene(state.candidates), round: null,
      status: formatMessage(f.previewedStatus, { n: state.candidates }),
      note: f.previewedNote,
    };
  }
  const progress = state.run?.progress ?? null;
  if (!progress) return { steps: null, scene: queuedScene(), round: null, status: f.queuedStatus, note: backgroundNote };
  const steps = surveySteps(progress, ui);
  const scene = stageScene(progress);
  return {
    steps, scene, round: formatMessage(MESSAGES[ui].survey.homeRound, { iteration: progress.iteration, rounds: progress.rounds }),
    status: runningStatus(steps, progress, ui),
    note: scene.papersPerCard > 1 ? `${backgroundNote}${formatMessage(f.cardsScaleSuffix, { n: scene.papersPerCard })}` : backgroundNote,
  };
}

export function SurveyFlow({ state, topicId }: { state: SurveyFlowState; topicId: string }) {
  const { ui, msg } = useI18n();
  const f = msg.survey.flow;
  const [layout, setLayout] = useState<StageLayout>({ compact: false, failure: null, columnPx: null });
  const [filter, setFilter] = useQueryField<PaperFilter>("stage", "all", undefined, "push");
  const progress = state.kind === "running" ? state.run?.progress ?? null : null;
  const candidates = state.kind === "previewed" ? state.candidates : null;
  const view = useMemo(() => describe(state, ui), [state.kind, progress, candidates, ui]);
  const activeIndex = view.steps?.findIndex((s) => s.state === "active") ?? -1;
  const papers = progress?.papers ?? [];
  const fetching = papers.find((p) => p.stage === "acquire" && p.state === "running") ?? null;
  const runId = state.kind === "running" ? state.run?.run_id ?? null : null;
  const active = view.steps?.[activeIndex] ?? null;
  const columns = layout.columnPx === null ? undefined : ({ "--sflow-col": `${layout.columnPx}px` } as CSSProperties);
  return (
    <section className={`pcard sflow${layout.compact ? " compact" : ""}`} aria-label={f.ariaLabel}>
      <div className="sflow-head">
        <b>{state.kind === "previewed" ? f.titles.previewed : <Wait noRole timer={state.kind === "searching"}>{f.titles[state.kind]}</Wait>}</b>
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
            {f.stageLoadFailed}<button type="button" className="ghost sm" onClick={() => window.location.reload()}>{msg.errorBoundary.reload}</button>
          </div>
        )}
      </div>
      <FulltextBar counts={progress?.fulltext ?? []} active={fetching} />
      <PaperFlow papers={papers} filter={filter} onFilter={setFilter} />
      <div className="pcard-by">{view.note}</div>
    </section>
  );
}
