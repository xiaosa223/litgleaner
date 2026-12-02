// 阅读路线（零模型费用，docs/READING-ROUTE.md）和课题地图（先预览费用再生成，docs/TOPIC-MAP.md）。
import { useCallback, useEffect, useMemo, useState } from "react";
import { AttachPdf } from "../AddPaper";
import { GoalLabel, GoalReuse } from "../GoalLabel";
import { ApiError, api, missingModel, topicApi } from "../api";
import { useI18n } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import { savedTask, saveTask } from "../prefs";
import { navigate, paths } from "../router";
import { MissingPdf, Modal, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { jobText, money, routeGroups, type MapPreview, type MapStatus, type ReadingRoute, type RoutePaper } from "../topicView";
import { Wait } from "../Wait";

const POLL_MS = 4000;

function Quotes({ links, topicId }: { topicId: string; links: RoutePaper["goal_links"] }) {
  const { ui, msg, t } = useI18n();
  // 只有核验通过的才作为作者原话显示
  const quotes = links.filter((link) => link.verified && link.quote);
  if (quotes.length === 0) return null;
  return (
    <details className="route-quotes">
      <summary><span className="badge b-author">{msg.common.authorQuote}</span> {t(msg.topicRoute.authorQuotesSummary, { n: quotes.length })}</summary>
      {quotes.map((link) => (
        <blockquote className="author" key={`${link.goal_id}-${link.page}-${link.quote}`}>
          <GoalLabel id={link.goal_id} topicId={topicId} /> {ui === "en" ? `"${link.quote}"` : `“${link.quote}”`}
          {link.page !== null && <span className="tag">{t(msg.topicRoute.pageSuffix, { n: link.page + 1 })}</span>}
        </blockquote>
      ))}
    </details>
  );
}

function RouteItem({ paper, no, onReload, topicId }: { topicId: string; paper: RoutePaper; no: number; onReload: () => void }) {
  const { msg, t } = useI18n();
  const r = msg.topicRoute;
  const toast = useToast();
  const year = paper.published_at?.slice(0, 4);
  const statusLabel = paper.reading_status ? r.readingStatuses[paper.reading_status] : null;
  const queueLater = async () => {
    try {
      await api.setReading(paper.paper_id, "queued");
      toast(r.queuedToast);
      onReload();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.actionFailed);
    }
  };
  return (
    <div className="route-item" data-workspace-anchor={paper.paper_id}>
      <span className="no">{no}</span>
      <div>
        <a className="t" href={paths.paper(paper.paper_id)} onClick={(e) => { e.preventDefault(); navigate(paths.paper(paper.paper_id)); }}>{paper.title}</a>
        {!paper.has_pdf && <> <MissingPdf /></>}
        <div className="pcard-by">
          {[year, paper.reading_value !== null ? t(r.readingScoreText, { score: paper.reading_value, provisional: paper.provisional ? r.provisionalSuffix : "" }) : null, statusLabel].filter(Boolean).join(" · ")}
        </div>
        <GoalReuse links={paper.goal_links} topicId={topicId} />
        <Quotes topicId={topicId} links={paper.goal_links} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4 }}>
        {paper.topic_citations > 0 && <span className="cited">{t(r.topicCitations, { n: paper.topic_citations })}</span>}
        {!paper.has_pdf && <AttachPdf paper={{ id: paper.paper_id, title: paper.title }} onAdded={onReload} />}
        {!paper.reading_status && <button className="ghost sm" onClick={() => void queueLater()}>{r.queueLaterBtn}</button>}
      </div>
    </div>
  );
}

export function RouteTab({ topicId }: { topicId: string }) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRoute;
  const [state, reload] = useAsync(() => topicApi.route(topicId), [topicId]);
  if (state.state === "loading") return <div className="view-msg"><Wait>{r.loadingRoute}</Wait></div>;
  if (state.state === "error") return <div className="view-msg">{state.message}</div>;
  const route = state.data;
  if (route.total === 0) return <div className="empty"><p>{r.noPapers}</p></div>;
  const groups = routeGroups(route.groups, ui).filter((g) => g.papers.length > 0);
  return (
    <>
      <p className="tag">{r.routeIntro}</p>
      {groups.map((group) => (
        <section key={group.kind}>
          <div className="route-head"><b>{group.label}</b><span className="route-count">{t(r.groupCount, { n: group.papers.length })}</span><span>{group.note}</span></div>
          {group.papers.map((paper, i) => <RouteItem topicId={topicId} key={paper.paper_id} paper={paper} no={i + 1} onReload={reload} />)}
        </section>
      ))}
      {route.ungrouped.length > 0 && (
        <details className="route-rest">
          <summary>{t(r.ungroupedSummary, { n: route.ungrouped.length })}</summary>
          {route.ungrouped.map((paper, i) => <RouteItem topicId={topicId} key={paper.paper_id} paper={paper} no={i + 1} onReload={reload} />)}
        </details>
      )}
    </>
  );
}

function papersById(route: ReadingRoute | null): Map<string, RoutePaper> {
  const papers = route ? [...route.groups.flatMap((g) => g.papers), ...route.ungrouped] : [];
  return new Map(papers.map(paper => [paper.paper_id, paper]));
}

function ConfirmMap({ plan, busy, error, onStart, onClose }: {
  plan: MapPreview; busy: boolean; error: string | null; onStart: () => void; onClose: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRoute;
  const cost = plan.cached_map_id ? r.mapEstimatedReuse
    : plan.estimated_usd === null ? r.mapEstimatedUnknown
      : t(r.mapEstimatedAmount, { amount: money(plan.estimated_usd, ui) });
  return (
    <Modal title={r.mapModalTitle} onClose={onClose} width={520}>
      <p className="d">{t(r.mapModalDesc, { n: plan.input_paper_ids.length, cost })}</p>
      {plan.warnings.map((warning) => <p key={warning} className="d tag">{warning}</p>)}
      {plan.omitted_paper_ids.length > 0 && <p className="d">{t(r.mapOmittedNote, { n: plan.omitted_paper_ids.length })}</p>}
      <div className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary" disabled={busy || plan.input_paper_ids.length === 0} onClick={onStart}>
          {busy ? <Wait inButton>{msg.survey.papers.submittingBtn}</Wait> : r.generateBtn}
        </button>
      </div>
    </Modal>
  );
}


function useMapJob(topicId: string, onDone: () => void) {
  const [job, setJob] = useState<MapStatus | null>(null);
  const [pending, setPending] = useState(() => savedTask("map-job", topicId));
  useEffect(() => {
    if (!pending) return;
    let alive = true;
    const check = () => topicApi.mapJob(topicId, pending).then((status) => {
      if (!alive) return;
      setJob(status);
      if (status.status === "pending") return;
      saveTask("map-job", topicId, null);
      setPending(null);
      if (status.status === "done") onDone();
    }, (error: unknown) => {
      // 任务已不存在就忘掉；其他错误下次再查
      if (alive && error instanceof ApiError && error.status === 404) { saveTask("map-job", topicId, null); setPending(null); }
    });
    void check();
    const timer = window.setInterval(() => void check(), POLL_MS);
    return () => { alive = false; window.clearInterval(timer); };
  }, [topicId, pending, onDone]);
  const track = useCallback((status: MapStatus) => {
    setJob(status);
    if (status.status === "pending") { saveTask("map-job", topicId, status.job_key); setPending(status.job_key); }
  }, [topicId]);
  return { job, generating: pending !== null, track };
}

export function MapTab({ topicId }: { topicId: string }) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRoute;
  const toast = useToast();
  const requireModel = useModelSetup();
  const [viewState, reload] = useAsync(() => topicApi.map(topicId), [topicId]);
  const [routeState, reloadRoute] = useAsync(() => topicApi.route(topicId), [topicId]);
  const papers = useMemo(() => papersById(routeState.state === "ready" ? routeState.data : null), [routeState]);
  const { job, generating, track } = useMapJob(topicId, reload);
  const [plan, setPlan] = useState<MapPreview | null>(null);
  const [busy, setBusy] = useState<"preview" | "start" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const preview = async () => {
    setBusy("preview");
    setError(null);
    try { setPlan(await topicApi.previewMap(topicId)); }
    catch (cause) { toast(cause instanceof Error ? cause.message : r.previewFailedToast); }
    finally { setBusy(null); }
  };
  const start = async (chosen: MapPreview) => {
    setBusy("start");
    setError(null);
    try {
      const status = await topicApi.startMap(topicId, chosen.plan_hash);
      track(status);
      setPlan(null);
      if (status.status === "done") reload();
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "map", () => void start(chosen));
      else setError(cause instanceof Error ? cause.message : r.submitFailed);
    } finally { setBusy(null); }
  };

  if (viewState.state === "loading") return <div className="view-msg"><Wait>{r.loadingMap}</Wait></div>;
  if (viewState.state === "error") return <div className="view-msg">{viewState.message}</div>;
  const view = viewState.data;
  const action = (label: string) => (
    <button className={view.result ? "ghost" : "primary"} disabled={busy !== null || generating || view.total_papers === 0} onClick={() => void preview()}>
      {busy === "preview" ? <Wait inButton>{r.preparingBtn}</Wait> : generating ? <Wait inButton>{r.generatingBtn}</Wait> : label}
    </button>
  );
  return (
    <>
      {generating && <div className="pcard" role="status" style={{ marginBottom: 12 }}><Wait noRole>{jobText("pending", null, ui)}</Wait></div>}
      {!generating && job?.status === "dead" && <div className="degraded" role="alert" style={{ marginBottom: 12 }}>{jobText(job.status, job.last_error, ui)}</div>}
      {!view.result ? (
        <div className="empty">
          <h2>{r.emptyMapTitle}</h2>
          <p>{view.total_papers === 0 ? r.noPapers : t(r.emptyMapDesc, { n: view.total_papers })}</p>
          {action(r.generateMapBtn)}
        </div>
      ) : (
        <>
          {(view.stale || view.new_paper_ids.length > 0) && (
            <div className="pcard" style={{ marginBottom: 12 }}>
              <div className="pcard-top">
                <div style={{ flex: 1 }} className="pcard-by">
                  {view.stale ? t(r.stalePrefix, { reasons: view.stale_reasons.join(r.staleJoiner) }) : ""}
                  {view.new_paper_ids.length > 0 ? t(r.newPapersUnmapped, { n: view.new_paper_ids.length }) : ""}
                  {r.staleManualNote}
                </div>
                {action(r.regenerateBtn)}
              </div>
            </div>
          )}
          <div className="map-grid">
            {view.result.groups.map((group) => (
              <div className="panel-card map-card" key={group.name}>
                <h4>{group.name}<span>{t(r.groupPaperCount, { n: group.paper_ids.length })}</span></h4>
                <p><span className="badge b-model">{r.modelSummaryBadge}</span> {group.description}</p>
                <ul>{group.paper_ids.map(id => {
                  const paper = papers.get(id);
                  return (
                    <li key={id}>
                      <a href={paths.paper(id)} onClick={(e) => { e.preventDefault(); navigate(paths.paper(id)); }}>{paper?.title ?? (routeState.state === "loading" ? <Wait timer={false}>{r.loadingTitleWait}</Wait> : r.titleUnavailable)}</a>
                      {paper?.has_pdf === false && <> <MissingPdf /> <AttachPdf paper={{ id, title: paper.title }} onAdded={reloadRoute} /></>}
                    </li>
                  );
                })}</ul>
              </div>
            ))}
          </div>
          {view.ungrouped.length > 0 && <p className="quiet">{t(r.ungroupedMapNote, { n: view.ungrouped.length })}</p>}
          {view.result.warnings.map((warning) => <p key={warning} className="tag">{warning}</p>)}
          <p className="tag">{t(r.generatedMeta, { model: view.result.model, date: view.result.created_at.slice(0, 10) })}</p>
        </>
      )}
      {plan && <ConfirmMap plan={plan} busy={busy === "start"} error={error} onStart={() => void start(plan)} onClose={() => setPlan(null)} />}
    </>
  );
}
