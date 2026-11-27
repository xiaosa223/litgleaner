// 课题调研：先预览（请求来源、不调用模型）→ 看清候选数和费用后确认 → 后台逐轮执行（第 7.5 节，docs/SURVEY.md）。
import { ArrowRight, Telescope } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError, api, missingModel, topicApi } from "../api";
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
  const groups = candidateGroups(plan.candidates);
  const rejected = rejectedNote(plan.locally_rejected ?? 0);
  return (
    <Modal title="确认开始调研" onClose={onClose} width={640}>
      {surveyEstimate(plan).map((line) => <p key={line} className="d">{line}</p>)}
      {groups.length > 0 && (
        <div className="panel-card cand">
          <h4>找到的候选论文</h4>
          <p className="tag">先看一眼是不是你要的。不对的话取消，到“检索词”里改完再来，这一步还没有调用模型。</p>
          {groups.map((group) => (
            <details key={group.key} className="cand-group" open={groups.length === 1}>
              <summary><span>{group.label}</span><span className="num">{group.titles.length} 篇</span></summary>
              <ol>{group.titles.map((title, i) => <li key={`${i}:${title}`}>{title}</li>)}</ol>
            </details>
          ))}
          {rejected && <p className="tag">{rejected}</p>}
          {unanchored(plan.candidates) && <p className="tag cand-warn">这个课题没有标“必须出现”的词，任意一个检索词命中的论文都会取回。结果太杂时，到“检索词”里把你限定的对象（数据集、方法、模型）标为必须出现。</p>}
        </div>
      )}
      {plan.uncovered.length > 0 && (
        <div className="panel-card" style={{ marginTop: 8 }}>
          <h4>这次没有覆盖到的</h4>
          <ul>
            {uncoveredLines(plan.uncovered).map((line) => <li key={line}>{line}</li>)}
          </ul>
        </div>
      )}
      <div className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>取消</button>
        <button className="primary" disabled={busy || plan.candidates.length === 0} onClick={onStart}>
          {busy ? <Wait inButton>正在提交…</Wait> : plan.candidates.length === 0 ? "没有候选论文" : "开始调研"}
        </button>
      </div>
    </Modal>
  );
}

function Receipts({ sources }: { sources: SurveyRound["sources"] }) {
  const groups = receiptGroups(sources);
  return (
    <details className="panel-card survey-receipts">
      <summary>检索细节：用了哪些数据源</summary>
      {groups.length === 0 && <div className="tag">没有记录来源回执。</div>}
      {groups.map((group) => (
        <div className="rcpt" key={group.source}>
          <div className="rcpt-row rcpt-src"><span>{group.label} API</span><span className="num">{group.fetched} 条</span></div>
          {group.rows.map((row) => {
            const note = receiptNote(row);
            return (
              <div className="rcpt-item" key={row.mode}>
                <div className="rcpt-row"><span>{row.modeLabel}</span><span className={`num${allFailed(row) ? " bad" : ""}`}>{allFailed(row) ? "失败" : `${row.fetched} 条`}</span></div>
                {note && <div className="rcpt-note">{note}</div>}
              </div>
            );
          })}
        </div>
      ))}
      {groups.length > 0 && <div className="tag" style={{ marginTop: 6 }}>条数是各次查询取回的记录之和，同一篇论文可能重复出现。</div>}
    </details>
  );
}

function VenueOverview({ topicId, completed }: { topicId: string; completed: number }) {
  const [state] = useAsync(() => topicApi.surveyVenues(topicId), [topicId, completed]);
  if (state.state !== "ready" || state.data.total === 0) return null;
  const { total, with_metrics, preprints, items } = state.data;
  const named = items.filter(item => item.name);
  return (
    <section className="panel-card venue-overview" aria-label="这些论文发在哪里">
      <h4>这些论文发在哪里</h4>
      <p className="tag">
        {total} 篇相关论文，{with_metrics} 篇有你导入的分区或影响因子{preprints > 0 ? `，${preprints} 篇是预印本` : ""}。
      </p>
      <ul className="venue-list">
        {named.map(item => (
          <li key={item.name}>
            <span className="venue-name">{item.name}</span>
            {item.tier && <span className="pub-badge">{item.tier}</span>}
            {item.preprint && <span className="pub-badge">预印本</span>}
            <span className="num">{item.count} 篇</span>
          </li>
        ))}
      </ul>
      {with_metrics === 0 && <p className="tag">在设置里导入期刊分区表后，这里会显示分区。</p>}
    </section>
  );
}

function Rounds({ rounds, topicId }: { rounds: SurveyRound[]; topicId: string }) {
  const last = rounds[rounds.length - 1];
  const gaps = uncoveredLines(last.uncovered);
  return (
    <>
      <h2 className="block-title">每一轮</h2>
      <table className="plain">
        <thead><tr><th>轮次</th><th className="num">候选</th><th className="num">以前没见过</th><th className="num">其中相关</th><th className="num">覆盖度</th><th className="num">费用</th></tr></thead>
        <tbody>
          {rounds.map((r) => (
            <tr key={r.number}>
              <td>第 {r.number} 轮{r.cancelled ? "（已取消）" : ""}</td>
              <td className="num">{r.candidates}</td><td className="num">{r.new_papers}</td><td className="num">{r.new_passed}</td>
              <td className="num">{r.coverage === null ? "—" : pct(r.coverage)}</td><td className="num">{money(r.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <VenueOverview topicId={topicId} completed={rounds.length} />
      <div className="two" style={{ marginTop: 20 }}>
        <div className="panel-card">
          <h4>没有覆盖的范围</h4>
          {gaps.length === 0 ? <div className="tag">没有记录到明显的缺口。</div> : <ul className="gap-list">{gaps.map((line) => <li key={line}>{line}</li>)}</ul>}
          <div className="tag" style={{ marginTop: 6 }}>本轮比例按新增相关论文数除以去重候选数计算。</div>
        </div>
        <Receipts sources={last.sources} />
      </div>
    </>
  );
}

function Summary({ topicId, rounds, busy, onStart, onRoute }: {
  topicId: string; rounds: SurveyRound[]; busy: boolean; onStart: () => void; onRoute?: () => void;
}) {
  const toast = useToast();
  const [retrying, setRetrying] = useState(false);
  const totals = surveyTotals(rounds);
  const advice = surveyAdvice(rounds);
  const last = rounds[rounds.length - 1];
  const candidates = useRolling(last.candidates);
  const fresh = useRolling(totals.fresh);
  const relevant = useRolling(totals.relevant);
  const retryMissing = async () => {
    setRetrying(true);
    try {
      const { queued } = await api.retryMissingFulltext(topicId);
      toast(queued > 0 ? `已为本课题 ${queued} 篇缺原文论文排队补抓（零模型费用）` : "本课题相关论文目前没有缺原文的条目");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "补抓失败");
    } finally { setRetrying(false); }
  };
  return (
    <>
      <div className="stats">
        <div className="stat"><b>{candidates}</b><span>最近一轮去重候选</span></div>
        <div className="stat"><b>{fresh}</b><span>累计新增论文</span></div>
        <div className="stat"><b>{relevant}</b><span>其中与课题相关</span></div>
        <div className={`stat${advice?.covered ? " good" : ""}`}><b>{last.coverage === null ? "—" : pct(last.coverage)}</b><span>最近一轮里新的相关论文</span></div>
      </div>
      {advice && (
        <div className="pcard" style={{ marginTop: 12 }}>
          <div className="pcard-top">
            <div style={{ flex: 1 }}><b>{advice.title}</b><div className="pcard-by">{advice.text}</div></div>
            <button className="ghost" disabled={busy} onClick={onStart} title="执行前会先显示预计篇数和费用">再扩展一轮</button>
          </div>
        </div>
      )}
      <div className="survey-next">
        {onRoute && totals.relevant > 0 && (
          <button className="primary sm" onClick={onRoute}>按阅读路线开始读<ArrowRight size={14} aria-hidden /></button>
        )}
        <button className="ghost sm" disabled={retrying} onClick={() => void retryMissing()}>
          {retrying ? <Wait inButton>正在提交…</Wait> : "补抓缺失原文"}
        </button>
        <span className="tag">累计费用 {money(totals.cost)}。</span>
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
  const [result, retry] = useAsync(() => topicApi.surveyGoals(topicId), [topicId, completed]);
  return (
    <section className="query-block" aria-label="研究目标覆盖">
      <h2 className="block-title">研究目标覆盖</h2>
      {result.state === "loading" && <Wait>正在读取原文依据…</Wait>}
      {result.state === "error" && <p className="tag">{result.message} <button className="ghost sm" onClick={retry}>重试</button></p>}
      {result.state === "ready" && <ol className="gap-list">
        {goals.map(goal => <li key={goal.id}>{goal.text} · {result.data[goal.id] ? `${result.data[goal.id]} 篇有核验原文` : "尚无核验原文"}</li>)}
      </ol>}
    </section>
  );
}

export function SurveyTab({ topicId, goals, onRoute }: { topicId: string; goals: TopicGoal[]; onRoute?: () => void }) {
  const toast = useToast();
  const requireModel = useModelSetup();
  const [roundsState, reloadRounds] = useAsync(() => topicApi.rounds(topicId), [topicId]);
  const finished = useCallback((status: SurveyStatus) => { reloadRounds(); if (status.status === "done") toast("调研有新结果了"); }, [reloadRounds, toast]);
  const { run, running, track } = useSurveyRun(topicId, finished);
  const previewKey = `survey-preview:${topicId}`;
  const searched = usePending<SurveyPreview>(previewKey);
  const plan = searched?.state === "done" ? searched.value : null;
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (searched?.state !== "failed") return;
    toast(searched.message || "检索来源失败");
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
      else setError(cause instanceof Error ? cause.message : "提交失败");
    } finally { setStarting(false); }
  };

  if (roundsState.state === "loading") return <div className="view-msg"><Wait>正在读取调研记录…</Wait></div>;
  if (roundsState.state === "error") return <div className="view-msg">{roundsState.message}</div>;
  const rounds = roundsState.data;
  const flow: SurveyFlowState | null = running ? { kind: "running", run }
    : searched?.state === "running" ? { kind: "searching" }
    : plan ? { kind: "previewed", candidates: plan.candidates.length }
    : null;
  return (
    <>
      {flow && <SurveyFlow state={flow} topicId={topicId} />}
      {run && !running && run.status === "dead" && <div className="degraded" role="alert">{jobText(run.status, run.last_error)}</div>}
      {rounds.length === 0 ? flow === null && (
        <div className="empty">
          <span className="ico"><Telescope size={20} aria-hidden /></span>
          <h2>还没有调研过这个课题</h2>
          <p>调研会按你写的研究背景和目标，从各个学术来源找这个方向的综述、高被引论文和近两年的论文，再顺着引用扩展。开始前会先告诉你找到多少篇、大概花多少钱，确认后才调用模型。</p>
          <button className="primary" onClick={preview}>开始调研</button>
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
