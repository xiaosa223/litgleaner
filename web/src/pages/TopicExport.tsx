import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { missingModel, topicApi } from "../api";
import { useI18n } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import { paths, useQueryField } from "../router";
import { cellSummary, type ComparisonRow, type OutlinePreview, type OutlineStatus, type TopicOutline } from "../topicExport";
import { jobText, money } from "../topicView";
import { MissingPdf, Modal, SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";
import { GoalLabel } from "../GoalLabel";
import { AttachPdf } from "../AddPaper";

const POLL_MS = 3000;

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function OutlineCards({ result }: { result: TopicOutline }) {
  const { msg } = useI18n();
  const e = msg.topicExport;
  const titles = new Map(result.papers.map((p) => [p.paper_id, p.title]));
  return (
    <>
      {result.groups.map((group) => (
        <div key={group.name} className="pcard" style={{ cursor: "default" }}>
          <div className="pcard-top">
            <h3>{group.name}</h3>
            <span className="goal-refs">{group.goal_ids.map((g) => <GoalLabel key={g} id={g} topicId={result.topic_id} />)}</span>
          </div>
          <p className="pcard-sum">{group.description}</p>
          <ul className="list" style={{ marginTop: 8 }}>
            {group.paper_ids.map((pid) => (
              <li key={pid}><SpaLink className="link" href={paths.paper(pid)}>{titles.get(pid) ?? pid}</SpaLink></li>
            ))}
          </ul>
        </div>
      ))}
      {result.gaps.length > 0 && (
        <div className="pcard" style={{ cursor: "default" }}>
          <div className="pcard-top"><h3>{e.gapsTitle}</h3></div>
          <ul className="list" style={{ marginTop: 6 }}>
            {result.gaps.map((gap, idx) => (
              <li key={idx}>
                <div>{gap.description}</div>
                <div className="tag">
                  {e.gapsSourcePrefix}{gap.paper_ids.map((pid, i) => (
                    <span key={pid}>{i > 0 && e.gapsJoiner}<SpaLink className="link" href={paths.paper(pid)}>{titles.get(pid) ?? pid}</SpaLink></span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function OutlinePreviewModal({ preview, busy, onClose, onConfirm }: {
  preview: OutlinePreview; busy: boolean; onClose: () => void; onConfirm: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const e = msg.topicExport;
  const cost = preview.cached_outline_id
    ? e.outlineCostReuse
    : preview.estimated_usd !== null
      ? t(e.outlineCostApprox, { amount: money(preview.estimated_usd, ui) })
      : e.outlineCostUnknown;
  return (
    <Modal title={e.outlineModalTitle} onClose={onClose} width={480}>
      <p style={{ marginTop: 0 }}>
        {e.outlineModalSummary}<b>{t(e.outlineModalSummaryCount, { included: preview.input_paper_ids.length })}</b>
        {t(e.outlineModalSummaryTail, { total: preview.total_papers, tokens: preview.input_tokens, cost })}
      </p>
      {preview.omitted_paper_ids.length > 0 && (
        <p className="tag">{t(e.outlineOmitted, { n: preview.omitted_paper_ids.length })}</p>
      )}
      {preview.warnings.map((w, i) => <div key={i} className="tag">{w}</div>)}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary sm" disabled={busy || preview.input_paper_ids.length === 0} onClick={onConfirm}>
          {preview.cached_outline_id ? e.reuseCachedBtn : e.confirmGenerateBtn}
        </button>
      </div>
    </Modal>
  );
}

function useOutlineActions(topicId: string, reload: () => void) {
  const { msg } = useI18n();
  const e = msg.topicExport;
  const toast = useToast();
  const requireModel = useModelSetup();
  const [preview, setPreview] = useState<OutlinePreview | null>(null);
  const [job, setJob] = useState<OutlineStatus | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { setJob(null); setPreview(null); }, [topicId]);
  useEffect(() => {
    if (!job || job.status !== "pending") return;
    const key = job.job_key;
    let alive = true;
    const timer = window.setInterval(() => {
      topicApi.outlineJob(topicId, key).then((latest) => {
        if (!alive) return;
        if (latest.status === "done") { setJob(null); reload(); }
        else if (latest.status !== job.status || latest.last_error !== job.last_error) setJob(latest);
      }, () => undefined);
    }, POLL_MS);
    return () => { alive = false; window.clearInterval(timer); };
  }, [topicId, job?.job_key, job?.status, job?.last_error, reload]);

  const askPreview = async () => {
    setBusy(true);
    try { setPreview(await topicApi.previewOutline(topicId)); }
    catch (error) {
      const task = missingModel(error);
      if (task !== null) requireModel(task || "outline", () => void askPreview());
      else toast(error instanceof Error ? error.message : e.previewFailedToast);
    } finally { setBusy(false); }
  };

  const confirm = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      const started = await topicApi.startOutline(topicId, preview.plan_hash);
      setPreview(null);
      if (started.status === "done") reload(); else setJob(started);
    } catch (error) {
      const task = missingModel(error);
      if (task !== null) { setPreview(null); requireModel(task || "outline", () => void askPreview()); }
      else toast(error instanceof Error ? error.message : e.startFailedToast);
    } finally { setBusy(false); }
  };

  return { preview, setPreview, job, busy, askPreview, confirm };
}

function OutlineSection({ topicId }: { topicId: string }) {
  const { ui, msg, t } = useI18n();
  const e = msg.topicExport;
  const toast = useToast();
  const [view, reload] = useAsync(() => topicApi.outline(topicId), [topicId]);
  const { preview, setPreview, job, busy, askPreview, confirm } = useOutlineActions(topicId, reload);
  if (view.state === "loading") return <div className="view-msg"><Wait>{e.loadingOutline}</Wait></div>;
  if (view.state === "error") return <div className="warnbox">{view.message}</div>;
  const data = view.data;
  const result = data.result;
  const downloadOutline = (id: string) => void topicApi.downloadOutline(topicId, id).then(
    (blob) => saveBlob(blob, `litgleaner-${topicId}-outline.md`),
    (err: Error) => toast(err.message || e.exportFailedToast),
  );
  return (
    <section style={{ marginBottom: 28 }}>
      <div className="route-head">
        <b>{e.outlineTitle}</b>
        <span className="route-count">{t(e.readCountBadge, { n: data.total_papers })}</span>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          {result && <button className="ghost sm" onClick={() => downloadOutline(result.id)}>{e.exportMdBtn}</button>}
          <button className={result ? "ghost sm" : "primary sm"} disabled={busy || data.total_papers === 0} onClick={() => void askPreview()}>
            {result ? e.regenerateEllipsisBtn : e.previewGenerateBtn}
          </button>
        </div>
      </div>
      {data.total_papers === 0 && <p className="tag">{e.outlineEmptyHint}</p>}
      {job?.status === "pending" && <div className="gen-wait"><Wait>{jobText("pending", null, ui)}</Wait></div>}
      {job?.status === "dead" && <div className="warnbox" role="alert">{jobText("dead", job.last_error, ui)}</div>}
      {data.stale && <div className="warnbox">{t(e.outlineStaleWarn, { reasons: data.stale_reasons.join(e.semicolonJoiner) })}</div>}
      {data.new_paper_ids.length > 0 && <p className="tag">{t(e.outlineNewReadNote, { n: data.new_paper_ids.length })}</p>}
      {result && <OutlineCards result={result} />}
      {preview && <OutlinePreviewModal preview={preview} busy={busy} onClose={() => setPreview(null)} onConfirm={() => void confirm()} />}
    </section>
  );
}

function PaperComparison({ row, onChange }: { row: ComparisonRow; onChange: () => void }) {
  const { ui, msg } = useI18n();
  const e = msg.topicExport;
  const ref = useRef<HTMLTableRowElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  useLayoutEffect(() => {
    if (!ref.current || expanded) return;
    const nodes = Array.from(ref.current.querySelectorAll<HTMLElement>(".cmp-value"));
    const measure = () => setClipped(nodes.some(node => node.scrollHeight > node.clientHeight + 1));
    const observer = new ResizeObserver(measure);
    nodes.forEach(node => observer.observe(node));
    measure();
    return () => observer.disconnect();
  }, [row, expanded]);
  return (
    <tr ref={ref} data-workspace-anchor={row.paper_id} className={expanded ? "expanded" : undefined}>
      <td><SpaLink className="link" href={paths.paper(row.paper_id)}>{row.title}</SpaLink>
        {!row.has_pdf && <> <MissingPdf /> <AttachPdf paper={{ id: row.paper_id, title: row.title }} onAdded={onChange} /></>}
        {(row.extraction_stale || row.score_stale) && <small className="tag">{e.staleVersionSuffix}</small>}
        {(clipped || expanded) && <button className="linkbtn cmp-toggle" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>{expanded ? e.collapseDetail : e.expandDetail}</button>}
      </td>
      <td>{row.reading_value ?? "—"}</td>
      {["method", "datasets", "results"].map(key => <td key={key}><div className="cmp-value">{cellSummary(row.extraction, key, Infinity, ui)}</div></td>)}
    </tr>
  );
}

function ComparisonSection({ topicId, onDownload }: {
  topicId: string; onDownload: (task: () => Promise<Blob>, filename: string) => void;
}) {
  const { msg, t } = useI18n();
  const e = msg.topicExport;
  const [cmpFilter, setCmpFilter] = useQueryField("cmp", "all", ["all", "read"] as const, "push");
  const onlyRead = cmpFilter === "read";
  const [tableState, reloadTable] = useAsync(() => topicApi.comparison(topicId, undefined, onlyRead), [topicId, onlyRead]);
  return (
    <section style={{ marginBottom: 28 }}>
      <div className="route-head">
        <b>{e.comparisonTitle}</b>
        {tableState.state === "ready" && <span className="route-count">{t(e.papersCountBadge, { n: tableState.data.total })}</span>}
        <label className="tag" style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 8 }}>
          <input type="checkbox" checked={onlyRead} onChange={(ev) => setCmpFilter(ev.target.checked ? "read" : "all")} />{e.onlyReadPapers}
        </label>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadTable(topicId, "md", undefined, onlyRead), `litgleaner-${topicId}-comparison.md`)}>{e.exportMdBtn}</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadTable(topicId, "csv", undefined, onlyRead), `litgleaner-${topicId}-comparison.csv`)}>{e.exportCsvBtn}</button>
        </div>
      </div>
      {tableState.state === "loading" && <div className="view-msg"><Wait>{e.loadingComparison}</Wait></div>}
      {tableState.state === "error" && <div className="warnbox">{tableState.message}</div>}
      {tableState.state === "ready" && (
        tableState.data.rows.length === 0
          ? <p className="tag">{e.comparisonEmpty}</p>
          : (
            <div className="comparison-scroll">
              <table className="comparison-table">
                <colgroup><col className="cmp-title" /><col className="cmp-score" /><col /><col /><col /></colgroup>
                <thead><tr>{([e.cols.paper, e.cols.score, e.cols.method, e.cols.datasets, e.cols.results]).map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{tableState.data.rows.map(row => <PaperComparison key={row.paper_id} row={row} onChange={reloadTable} />)}</tbody>
              </table>
            </div>
          )
      )}
    </section>
  );
}

function ReferencesSection({ topicId, onDownload }: {
  topicId: string; onDownload: (task: () => Promise<Blob>, filename: string) => void;
}) {
  const { msg, t } = useI18n();
  const e = msg.topicExport;
  const toast = useToast();
  const [refs, setRefs] = useQueryField("refs", "all", ["all", "read"] as const, "push");
  const onlyRead = refs === "read";
  const [refsState] = useAsync(() => topicApi.references(topicId, onlyRead), [topicId, onlyRead]);
  return (
    <section>
      <div className="route-head">
        <b>{e.refsTitle}</b>
        {refsState.state === "ready" && <span className="route-count">{t(e.papersCountBadge, { n: refsState.data.total })}</span>}
        <label className="tag" style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 8 }}>
          <input type="checkbox" checked={onlyRead} onChange={(ev) => setRefs(ev.target.checked ? "read" : "all")} />{e.onlyReadPapers}
        </label>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          {refsState.state === "ready" && refsState.data.references.bibtex && (
            <button className="ghost sm" onClick={() => void navigator.clipboard.writeText(refsState.data.references.bibtex).then(() => toast(e.copiedBibtex), () => toast(e.copyFailed))}>{e.copyBibtexBtn}</button>
          )}
          {refsState.state === "ready" && refsState.data.references.gbt7714 && (
            <button className="ghost sm" onClick={() => void navigator.clipboard.writeText(refsState.data.references.gbt7714!).then(() => toast(e.copiedGbt), () => toast(e.copyFailed))}>{e.copyGbtBtn}</button>
          )}
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "bibtex", onlyRead), `litgleaner-${topicId}.bib`)}>{e.downloadBibBtn}</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "csl-json", onlyRead), `litgleaner-${topicId}.csl.json`)}>{e.downloadCslBtn}</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "gbt7714", onlyRead), `litgleaner-${topicId}-gbt7714.txt`)}>{e.downloadGbtBtn}</button>
        </div>
      </div>
      {refsState.state === "loading" && <div className="view-msg"><Wait>{e.loadingRefs}</Wait></div>}
      {refsState.state === "error" && <div className="warnbox">{refsState.message}</div>}
      {refsState.state === "ready" && (
        <>
          <p className="tag">{e.refsDisclaimer}</p>
          {refsState.data.needs_verification.length > 0 && (
            <div className="warnbox">
              <div>{t(e.needsVerificationNote, { n: refsState.data.needs_verification.length })}</div>
              <ul className="list" style={{ marginTop: 4 }}>
                {refsState.data.needs_verification.map((p) => (
                  <li key={p.id}><SpaLink className="link" href={paths.paper(p.id)}>{p.title}</SpaLink></li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export function ExportTab({ topicId }: { topicId: string }) {
  const { msg } = useI18n();
  const toast = useToast();
  const runDownload = (task: () => Promise<Blob>, filename: string) => void task().then(
    (blob) => saveBlob(blob, filename),
    (error: Error) => toast(error.message || msg.topicExport.exportFailedToast),
  );
  return (
    <div>
      <OutlineSection topicId={topicId} />
      <ComparisonSection topicId={topicId} onDownload={runDownload} />
      <ReferencesSection topicId={topicId} onDownload={runDownload} />
    </div>
  );
}
