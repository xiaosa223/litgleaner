// 首页顶部的“课题调研”：每个启用的课题一行，按调研状态给一个主操作（ADR 0015 决定 7，第 12.8 节）。
// 只读：开始调研跳到课题的“调研进度”标签，那里先预览费用再确认，这里不重复确认流程。
import { ArrowRight, Compass } from "lucide-react";
import { useEffect, useState } from "react";
import "./surveyFlow.css";
import { topicApi } from "./api";
import { useI18n } from "./i18n";
import { navigate, paths } from "./router";
import { homeSurvey } from "./surveyHome";
import type { SurveyStatus, TopicSummary } from "./topicView";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

const POLL_MS = 5000;

const topicTab = (id: string, tab: "survey" | "route") => `${paths.topic(id)}#${tab}`;

/** 轮询进行中的调研；结束后通知外层重新读调研记录。 */
function useRun(topicId: string, runId: string | null, onFinished: () => void): SurveyStatus | null {
  const [run, setRun] = useState<SurveyStatus | null>(null);
  useEffect(() => {
    if (!runId) return;
    let alive = true;
    const check = () => topicApi.survey(topicId, runId).then((status) => {
      if (!alive) return;
      setRun(status);
      if (status.status !== "pending") { window.clearInterval(timer); onFinished(); }
    }, () => { /* 查不到就下次再查；调研记录照常显示 */ });
    const timer = window.setInterval(() => void check(), POLL_MS);
    void check();
    return () => { alive = false; window.clearInterval(timer); };
  }, [topicId, runId, onFinished]);
  return run;
}

function Row({ topic, runId }: { topic: TopicSummary; runId: string | null }) {
  const { ui, msg, t } = useI18n();
  const [rounds, reload] = useAsync(() => topicApi.rounds(topic.id), [topic.id]);
  const run = useRun(topic.id, runId, reload);
  if (rounds.state === "loading") {
    return <div className="pcard sh-row"><div className="sh-main"><b>{topic.name}</b><div className="pcard-by"><Wait timer={false}>{msg.homeSurvey.loadingRecords}</Wait></div></div></div>;
  }
  if (rounds.state === "error") {
    return <div className="pcard sh-row"><div className="sh-main"><b>{topic.name}</b><div className="pcard-by">{rounds.message}</div></div></div>;
  }
  const state = homeSurvey(topic.terms, rounds.data, runId && !run ? { run_id: runId, status: "pending", rounds: [], last_error: null } : run, ui);
  const go = (tab: "survey" | "route") => navigate(topicTab(topic.id, tab));
  return (
    <div className="pcard sh-row">
      <div className="sh-main">
        <b className="sh-name">{topic.name}</b>
        {state.kind === "never" && <div className="pcard-by">{state.text}</div>}
        {state.kind === "running" && (
          <>
            <div className="sh-doing" role="status">{state.round && <span className="sh-round">{state.round}</span>}<Wait noRole timer={false}>{state.text}</Wait></div>
            {state.total > 0
              ? <div className="sflow-bar" role="progressbar" aria-valuemin={0} aria-valuemax={state.total} aria-valuenow={state.done} aria-label={msg.homeSurvey.stepProgressLabel}><i style={{ width: `${Math.min(100, (state.done / state.total) * 100)}%` }} /></div>
              : <div className="sflow-bar indeterminate"><i /></div>}
          </>
        )}
        {state.kind === "done" && (
          <>
            <div className="sh-found">{t(msg.homeSurvey.foundSummary, { n: state.relevant, title: state.title })}</div>
            <div className="pcard-by">{state.text}</div>
          </>
        )}
      </div>
      {state.kind === "never" && <button className="primary sm" onClick={() => go("survey")}>{topic.terms === 0 ? msg.homeSurvey.draftTermsBtn : msg.homeSurvey.startSurveyBtn}</button>}
      {state.kind === "running" && <button className="ghost" onClick={() => go("survey")}>{msg.homeSurvey.viewProgressBtn}</button>}
      {state.kind === "done" && <button className="ghost" onClick={() => go("route")}>{msg.homeSurvey.readingRouteBtn}<ArrowRight size={14} aria-hidden /></button>}
    </div>
  );
}

async function load() {
  const [topics, active] = await Promise.all([
    topicApi.list(),
    // 只影响“进行中”的显示；查不到时按调研记录显示
    topicApi.activeSurveys().catch(() => []),
  ]);
  return { topics, active: new Map(active.map((a) => [a.topic_id, a.run_id])) };
}

/** hideEmpty：首页已经显示了“读一篇论文 / 调研一个课题”欢迎卡片时，不再重复入口。 */
export function HomeSurvey({ hideEmpty }: { hideEmpty: boolean }) {
  const { msg, t } = useI18n();
  const [state] = useAsync(load, []);
  if (state.state !== "ready") return null; // 首页其余内容先出来；课题读不到时不占位
  const active = state.data.topics.filter((topic) => topic.status === "active");
  if (active.length === 0 && hideEmpty) return null;
  const idle = state.data.topics.length - active.length;
  return (
    <section>
      <h2 className="block-title">{msg.homeSurvey.sectionTitle}</h2>
      {active.map((topic) => <Row key={topic.id} topic={topic} runId={state.data.active.get(topic.id) ?? null} />)}
      {active.length === 0 && (
        <div className="pcard sh-row">
          <span className="sh-ico"><Compass size={18} aria-hidden /></span>
          <div className="sh-main">
            <b>{msg.homeSurvey.emptyTitle}</b>
            <div className="pcard-by">{msg.homeSurvey.emptyDesc}{idle > 0 ? t(msg.homeSurvey.idleTopicsSuffix, { n: idle }) : ""}</div>
          </div>
          {idle > 0 && <button className="ghost" onClick={() => navigate(paths.topics)}>{msg.homeSurvey.viewTopicsBtn}</button>}
          <button className="primary sm" onClick={() => navigate(`${paths.topics}#new`)}>{msg.homeSurvey.newTopicBtn}</button>
        </div>
      )}
    </section>
  );
}
