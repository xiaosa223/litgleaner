// 课题调研：先预览（请求来源、不调用模型）→ 看清候选数和费用后确认 → 后台逐轮执行（第 7.5 节，docs/SURVEY.md）。
import { ArrowRight, Telescope } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, missingModel, topicApi } from "../api";
import { useI18n } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import { clearPending, runPending, usePending } from "../pending";
import { savedTask, saveTask } from "../prefs";
import { Modal, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { useRolling } from "../useMotion";
import { jobText, money, pct, surveyAdvice, surveyEstimate, surveyTotals, type SurveyPreview, type SurveyRound, type SurveyStatus } from "../topicView";
import { Wait } from "../Wait";
import { SurveyFlow, type SurveyFlowState } from "../SurveyFlow";
import { allFailed, receiptGroups, receiptNote, uncoveredLines } from "../surveyReceipts";
import { candidateGroups, rejectedNote, unanchored } from "../surveyCandidates";
import type { TopicGoal } from "../types";

const POLL_MS = 5000;

function ConfirmSurvey({ plan, busy, error, onStart, onClose }: {
  plan: SurveyPreview; busy: boolean; error: string | null; onStart: () => void; onClose: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const groups = candidateGroups(plan.candidates, ui);
  const rejected = rejectedNote(plan.locally_rejected ?? 0, ui);
  return (
    <Modal title={s.confirmTitle} onClose={onClose} width={640}>
      {surveyEstimate(plan, ui).map((line) => <p key={line} className="d">{line}</p>)}
      {groups.length > 0 && (
        <div className="panel-card cand">
          <h4>{s.candidatesTitle}</h4>
          <p className="tag">{s.candidatesHint}</p>
          {groups.map((group) => (
            <details key={group.key} className="cand-group" open={groups.length === 1}>
              <summary><span>{group.label}</span><span className="num">{t(s.candidatesCount, { n: group.titles.length })}</span></summary>
              <ol>{group.titles.map((title, i) => <li key={`${i}:${title}`}>{title}</li>)}</ol>
            </details>
          ))}
          {rejected && <p className="tag">{rejected}</p>}
          {unanchored(plan.candidates) && <p className="tag cand-warn">{s.unanchoredWarn}</p>}
        </div>
      )}
      {plan.uncovered.length > 0 && (
        <div className="panel-card" style={{ marginTop: 8 }}>
          <h4>{s.uncoveredTitle}</h4>
          <ul>
            {uncoveredLines(plan.uncovered, ui).map((line) => <li key={line}>{line}</li>)}
          </ul>
        </div>
      )}
      <div className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary" disabled={busy || plan.candidates.length === 0} onClick={onStart}>
          {busy ? <Wait inButton>{msg.survey.papers.submittingBtn}</Wait> : plan.candidates.length === 0 ? s.noCandidatesBtn : s.startSurveyBtn}
        </button>
      </div>
    </Modal>
  );
}

function Receipts({ sources }: { sources: SurveyRound["sources"] }) {
  const { ui, msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const groups = receiptGroups(sources, ui);
  return (
    <details className="panel-card survey-receipts">
      <summary>{s.receiptsSummary}</summary>
      {groups.length === 0 && <div className="tag">{s.noReceipts}</div>}
      {groups.map((group) => (
        <div className="rcpt" key={group.source}>
          <div className="rcpt-row rcpt-src"><span>{t(s.apiSuffix, { label: group.label })}</span><span className="num">{t(s.fetchedRecords, { n: group.fetched })}</span></div>
          {group.rows.map((row) => {
            const note = receiptNote(row, ui);
            return (
              <div className="rcpt-item" key={row.mode}>
                <div className="rcpt-row"><span>{row.modeLabel}</span><span className={`num${allFailed(row) ? " bad" : ""}`}>{allFailed(row) ? s.failedStatus : t(s.fetchedRecords, { n: row.fetched })}</span></div>
                {note && <div className="rcpt-note">{note}</div>}
              </div>
            );
          })}
        </div>
      ))}
      {groups.length > 0 && <div className="tag" style={{ marginTop: 6 }}>{s.receiptsFootnote}</div>}
    </details>
  );
}

function VenueOverview({ topicId, completed }: { topicId: string; completed: number }) {
  const { msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const [state] = useAsync(() => topicApi.surveyVenues(topicId), [topicId, completed]);
  if (state.state !== "ready" || state.data.total === 0) return null;
  const { total, with_metrics, preprints, items } = state.data;
  const named = items.filter(item => item.name);
  return (
    <section className="panel-card venue-overview" aria-label={s.venuesAria}>
      <h4>{s.venuesTitle}</h4>
      <p className="tag">
        {t(s.venuesSummary, { total, metrics: with_metrics, preprints: preprints > 0 ? t(s.venuesPreprintCount, { n: preprints }) : "" })}
      </p>
      <ul className="venue-list">
        {named.map(item => (
          <li key={item.name}>
            <span className="venue-name">{item.name}</span>
            {item.tier && <span className="pub-badge">{item.tier}</span>}
            {item.preprint && <span className="pub-badge">{s.preprintBadge}</span>}
            <span className="num">{t(s.candidatesCount, { n: item.count })}</span>
          </li>
        ))}
      </ul>
      {with_metrics === 0 && <p className="tag">{s.venuesNoMetricsHint}</p>}
    </section>
  );
}

function Rounds({ rounds, topicId }: { rounds: SurveyRound[]; topicId: string }) {
  const { ui, msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const last = rounds[rounds.length - 1];
  const gaps = uncoveredLines(last.uncovered, ui);
  return (
    <>
      <h2 className="block-title">{s.roundsHeading}</h2>
      <table className="plain">
        <thead><tr><th>{s.colRound}</th><th className="num">{s.colCandidates}</th><th className="num">{s.colFresh}</th><th className="num">{s.colRelevant}</th><th className="num">{s.colCoverage}</th><th className="num">{s.colCost}</th></tr></thead>
        <tbody>
          {rounds.map((r) => (
            <tr key={r.number}>
              <td>{t(s.roundNumber, { n: r.number })}{r.cancelled ? s.cancelledSuffix : ""}</td>
              <td className="num">{r.candidates}</td><td className="num">{r.new_papers}</td><td className="num">{r.new_passed}</td>
              <td className="num">{r.coverage === null ? "—" : pct(r.coverage)}</td><td className="num">{money(r.cost_usd, ui)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <VenueOverview topicId={topicId} completed={rounds.length} />
      <div className="two" style={{ marginTop: 20 }}>
        <div className="panel-card">
          <h4>{s.gapsTitle}</h4>
          {gaps.length === 0 ? <div className="tag">{s.noGaps}</div> : <ul className="gap-list">{gaps.map((line) => <li key={line}>{line}</li>)}</ul>}
          <div className="tag" style={{ marginTop: 6 }}>{s.coverageFootnote}</div>
        </div>
        <Receipts sources={last.sources} />
      </div>
    </>
  );
}

function Summary({ topicId, rounds, busy, onStart, onRoute }: {
  topicId: string; rounds: SurveyRound[]; busy: boolean; onStart: () => void; onRoute?: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const toast = useToast();
  const [retrying, setRetrying] = useState(false);
  const totals = surveyTotals(rounds);
  const advice = surveyAdvice(rounds, ui);
  const last = rounds[rounds.length - 1];
  const candidates = useRolling(last.candidates);
  const fresh = useRolling(totals.fresh);
  const relevant = useRolling(totals.relevant);
  const retryMissing = async () => {
    setRetrying(true);
    try {
      const { queued } = await api.retryMissingFulltext(topicId);
      toast(queued > 0 ? t(s.retryMissingSuccess, { n: queued }) : s.retryMissingNone);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : s.retryMissingFail);
    } finally { setRetrying(false); }
  };
  return (
    <>
      <div className="stats">
        <div className="stat"><b>{candidates}</b><span>{s.statCandidates}</span></div>
        <div className="stat"><b>{fresh}</b><span>{s.statFresh}</span></div>
        <div className="stat"><b>{relevant}</b><span>{s.statRelevant}</span></div>
        <div className={`stat${advice?.covered ? " good" : ""}`}><b>{last.coverage === null ? "—" : pct(last.coverage)}</b><span>{s.statCoverage}</span></div>
      </div>
      {advice && (
        <div className="pcard" style={{ marginTop: 12 }}>
          <div className="pcard-top">
            <div style={{ flex: 1 }}><b>{advice.title}</b><div className="pcard-by">{advice.text}</div></div>
            <button className="ghost" disabled={busy} onClick={onStart} title={s.expandOneMoreTitle}>{s.expandOneMoreBtn}</button>
          </div>
        </div>
      )}
      <div className="survey-next">
        {onRoute && totals.relevant > 0 && (
          <button className="primary sm" onClick={onRoute}>{s.startReadingRoute}<ArrowRight size={14} aria-hidden /></button>
        )}
        <button className="ghost sm" disabled={retrying} onClick={() => void retryMissing()}>
          {retrying ? <Wait inButton>{msg.survey.papers.submittingBtn}</Wait> : s.retryMissingBtn}
        </button>
        <span className="tag">{t(s.totalCostNote, { cost: money(totals.cost, ui) })}</span>
      </div>
    </>
  );
}

function useSurveyRun(topicId: string, onFinished: (status: SurveyStatus) => void) {
  const [run, setRun] = useState<SurveyStatus | null>(null);
  const [runId, setRunId] = useState(() => savedTask("survey-run", topicId));
  useEffect(() => {
    if (!runId) return;
    let alive = true;
    const check = () => topicApi.survey(topicId, runId).then((status) => {
      if (!alive) return;
      setRun(status);
      if (status.status !== "pending") { saveTask("survey-run", topicId, null); setRunId(null); onFinished(status); }
    }, (error: unknown) => {
      // 记着的任务已不存在（换了数据库等）：忘掉它，不然按钮会一直不可用；其他错误下次再查
      if (alive && error instanceof ApiError && error.status === 404) { saveTask("survey-run", topicId, null); setRunId(null); }
    });
    void check();
    const timer = window.setInterval(() => void check(), POLL_MS);
    return () => { alive = false; window.clearInterval(timer); };
  }, [topicId, runId, onFinished]);
  // 本机没记着运行编号（换了浏览器、从命令行启动）时，问一次服务端有没有进行中的调研
  useEffect(() => {
    if (runId) return;
    let alive = true;
    topicApi.activeSurveys().then((list) => {
      const hit = list.find((item) => item.topic_id === topicId);
      if (alive && hit) { saveTask("survey-run", topicId, hit.run_id); setRunId(hit.run_id); }
    }, () => { /* 只是补充；查不到时和以前一样只看本机记录，调研记录照常显示 */ });
    return () => { alive = false; };
  }, [topicId, runId]);
  const track = useCallback((status: SurveyStatus) => { saveTask("survey-run", topicId, status.run_id); setRun(status); setRunId(status.run_id); }, [topicId]);
  return { run, running: runId !== null, track };
}

function GoalCoverage({ topicId, goals, completed }: { topicId: string; goals: TopicGoal[]; completed: number }) {
  const { msg, t } = useI18n();
  const s = msg.survey.surveyTab;
  const [result, retry] = useAsync(() => topicApi.surveyGoals(topicId), [topicId, completed]);
  return (
    <section className="query-block" aria-label={s.goalCoverageAria}>
      <h2 className="block-title">{s.goalCoverageTitle}</h2>
      {result.state === "loading" && <Wait>{s.readingEvidence}</Wait>}
      {result.state === "error" && <p className="tag">{result.message} <button className="ghost sm" onClick={retry}>{msg.common.retry}</button></p>}
      {result.state === "ready" && <ol className="gap-list">
        {goals.map(goal => <li key={goal.id}>{goal.text} · {result.data[goal.id] ? t(s.goalVerifiedHits, { n: result.data[goal.id] }) : s.goalNoVerified}</li>)}
      </ol>}
    </section>
  );
}

export function SurveyTab({ topicId, goals, onRoute }: { topicId: string; goals: TopicGoal[]; onRoute?: () => void }) {
  const { ui, msg } = useI18n();
  const s = msg.survey.surveyTab;
  const finishedToastRef = useRef(s.finishedToast);
  finishedToastRef.current = s.finishedToast;
  const previewFailedRef = useRef(s.previewFailedToast);
  previewFailedRef.current = s.previewFailedToast;
  const toast = useToast();
  const requireModel = useModelSetup();
  const [roundsState, reloadRounds] = useAsync(() => topicApi.rounds(topicId), [topicId]);
  const finished = useCallback((status: SurveyStatus) => { reloadRounds(); if (status.status === "done") toast(finishedToastRef.current); }, [reloadRounds, toast]);
  const { run, running, track } = useSurveyRun(topicId, finished);
  const previewKey = `survey-preview:${topicId}`;
  const searched = usePending<SurveyPreview>(previewKey);
  const plan = searched?.state === "done" ? searched.value : null;
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (searched?.state !== "failed") return;
    toast(searched.message || previewFailedRef.current);
    clearPending(previewKey);
  }, [searched, previewKey, toast]);

  const preview = () => {
    setError(null);
    runPending(previewKey, () => topicApi.previewSurvey(topicId));
  };
  const start = async (chosen: SurveyPreview) => {
    setStarting(true);
    setError(null);
    try {
      track(await topicApi.startSurvey(topicId, chosen.id));
      clearPending(previewKey);
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "triage", () => void start(chosen)); // 配好模型后用同一份预览继续，幂等
      else setError(cause instanceof Error ? cause.message : s.submitFailed);
    } finally { setStarting(false); }
  };

  if (roundsState.state === "loading") return <div className="view-msg"><Wait>{s.loadingRecords}</Wait></div>;
  if (roundsState.state === "error") return <div className="view-msg">{roundsState.message}</div>;
  const rounds = roundsState.data;
  const flow: SurveyFlowState | null = running ? { kind: "running", run }
    : searched?.state === "running" ? { kind: "searching" }
    : plan ? { kind: "previewed", candidates: plan.candidates.length }
    : null;
  return (
    <>
      {flow && <SurveyFlow state={flow} topicId={topicId} />}
      {run && !running && run.status === "dead" && <div className="degraded" role="alert">{jobText(run.status, run.last_error, ui)}</div>}
      {rounds.length === 0 ? flow === null && (
        <div className="empty">
          <span className="ico"><Telescope size={20} aria-hidden /></span>
          <h2>{s.emptyTitle}</h2>
          <p>{s.emptyDesc}</p>
          <button className="primary" onClick={preview}>{s.startSurveyBtn}</button>
        </div>
      ) : (
        <>
          <Summary topicId={topicId} rounds={rounds} busy={flow !== null} onStart={preview} onRoute={onRoute} />
          {goals.length > 0 && <GoalCoverage topicId={topicId} goals={goals} completed={rounds.length} />}
          <Rounds rounds={rounds} topicId={topicId} />
        </>
      )}
      {plan && <ConfirmSurvey plan={plan} busy={starting} error={error} onStart={() => void start(plan)} onClose={() => clearPending(previewKey)} />}
    </>
  );
}
