import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { missingModel, topicApi } from "../api";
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
          <div className="pcard-top"><h3>研究空白候选（基于当前已读集合）</h3></div>
          <ul className="list" style={{ marginTop: 6 }}>
            {result.gaps.map((gap, idx) => (
              <li key={idx}>
                <div>{gap.description}</div>
                <div className="tag">
                  依据：{gap.paper_ids.map((pid, i) => (
                    <span key={pid}>{i > 0 && "、"}<SpaLink className="link" href={paths.paper(pid)}>{titles.get(pid) ?? pid}</SpaLink></span>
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
  return (
    <Modal title="生成综述骨架" onClose={onClose} width={480}>
      <p style={{ marginTop: 0 }}>
        将纳入当前课题下 <b>{preview.input_paper_ids.length}</b> 篇已读论文（共 {preview.total_papers} 篇，输入约 {preview.input_tokens} tokens）。
        {preview.cached_outline_id ? "已有完全匹配的缓存结果，确认后直接复用，不产生新费用。" : preview.estimated_usd !== null ? `预计费用约 ${money(preview.estimated_usd)}。` : "尚无历史均价，按实际 token 计费。"}
      </p>
      {preview.omitted_paper_ids.length > 0 && (
        <p className="tag">因预算上限省略了 {preview.omitted_paper_ids.length} 篇较早的论文。</p>
      )}
      {preview.warnings.map((w, i) => <div key={i} className="tag">{w}</div>)}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="ghost" onClick={onClose}>取消</button>
        <button className="primary sm" disabled={busy || preview.input_paper_ids.length === 0} onClick={onConfirm}>
          {preview.cached_outline_id ? "复用已有结果" : "确认生成"}
        </button>
      </div>
    </Modal>
  );
}

function useOutlineActions(topicId: string, reload: () => void) {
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
      else toast(error instanceof Error ? error.message : "预览失败");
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
      else toast(error instanceof Error ? error.message : "启动失败");
    } finally { setBusy(false); }
  };

  return { preview, setPreview, job, busy, askPreview, confirm };
}

function OutlineSection({ topicId }: { topicId: string }) {
  const toast = useToast();
  const [view, reload] = useAsync(() => topicApi.outline(topicId), [topicId]);
  const { preview, setPreview, job, busy, askPreview, confirm } = useOutlineActions(topicId, reload);
  if (view.state === "loading") return <div className="view-msg"><Wait>正在加载综述骨架…</Wait></div>;
  if (view.state === "error") return <div className="warnbox">{view.message}</div>;
  const data = view.data;
  const result = data.result;
  const downloadOutline = (id: string) => void topicApi.downloadOutline(topicId, id).then(
    (blob) => saveBlob(blob, `litgleaner-${topicId}-outline.md`),
    (e: Error) => toast(e.message || "导出失败"),
  );
  return (
    <section style={{ marginBottom: 28 }}>
      <div className="route-head">
        <b>综述骨架</b>
        <span className="route-count">已读 {data.total_papers} 篇</span>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          {result && <button className="ghost sm" onClick={() => downloadOutline(result.id)}>导出 Markdown</button>}
          <button className={result ? "ghost sm" : "primary sm"} disabled={busy || data.total_papers === 0} onClick={() => void askPreview()}>
            {result ? "重新生成…" : "预览并生成"}
          </button>
        </div>
      </div>
      {data.total_papers === 0 && <p className="tag">把读完的论文标为“已读”后，系统可按研究目标整理综述提纲与研究空白候选（不代写成段正文）。</p>}
      {job?.status === "pending" && <div className="gen-wait"><Wait>{jobText("pending", null)}</Wait></div>}
      {job?.status === "dead" && <div className="warnbox" role="alert">{jobText("dead", job.last_error)}</div>}
      {data.stale && <div className="warnbox">当前综述骨架基于旧输入或旧配置（{data.stale_reasons.join("；")}），可点击右上角重新生成。</div>}
      {data.new_paper_ids.length > 0 && <p className="tag">自上次生成后新增了 {data.new_paper_ids.length} 篇已读论文，重新生成即可纳入。</p>}
      {result && <OutlineCards result={result} />}
      {preview && <OutlinePreviewModal preview={preview} busy={busy} onClose={() => setPreview(null)} onConfirm={() => void confirm()} />}
    </section>
  );
}

function PaperComparison({ row, onChange }: { row: ComparisonRow; onChange: () => void }) {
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
        {(row.extraction_stale || row.score_stale) && <small className="tag"> · 旧版本</small>}
        {(clipped || expanded) && <button className="linkbtn cmp-toggle" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>{expanded ? "收起详情" : "展开详情"}</button>}
      </td>
      <td>{row.reading_value ?? "—"}</td>
      {["method", "datasets", "results"].map(key => <td key={key}><div className="cmp-value">{cellSummary(row.extraction, key, Infinity)}</div></td>)}
    </tr>
  );
}

function ComparisonSection({ topicId, onDownload }: {
  topicId: string; onDownload: (task: () => Promise<Blob>, filename: string) => void;
}) {
  const [cmpFilter, setCmpFilter] = useQueryField("cmp", "all", ["all", "read"] as const, "push");
  const onlyRead = cmpFilter === "read";
  const [tableState, reloadTable] = useAsync(() => topicApi.comparison(topicId, undefined, onlyRead), [topicId, onlyRead]);
  return (
    <section style={{ marginBottom: 28 }}>
      <div className="route-head">
        <b>方法对比表</b>
        {tableState.state === "ready" && <span className="route-count">{tableState.data.total} 篇</span>}
        <label className="tag" style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 8 }}>
          <input type="checkbox" checked={onlyRead} onChange={(e) => setCmpFilter(e.target.checked ? "read" : "all")} />仅已读论文
        </label>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadTable(topicId, "md", undefined, onlyRead), `litgleaner-${topicId}-comparison.md`)}>导出 Markdown</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadTable(topicId, "csv", undefined, onlyRead), `litgleaner-${topicId}-comparison.csv`)}>导出 CSV</button>
        </div>
      </div>
      {tableState.state === "loading" && <div className="view-msg"><Wait>正在整理对比表…</Wait></div>}
      {tableState.state === "error" && <div className="warnbox">{tableState.message}</div>}
      {tableState.state === "ready" && (
        tableState.data.rows.length === 0
          ? <p className="tag">当前课题下还没有通过初筛的论文。对比表由本地提取结果直接拼装，不消耗模型费用。</p>
          : (
            <div className="comparison-scroll">
              <table className="comparison-table">
                <colgroup><col className="cmp-title" /><col className="cmp-score" /><col /><col /><col /></colgroup>
                <thead><tr>{["论文", "分数", "方法", "数据集", "关键结果"].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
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
  const toast = useToast();
  const [refs, setRefs] = useQueryField("refs", "all", ["all", "read"] as const, "push");
  const onlyRead = refs === "read";
  const [refsState] = useAsync(() => topicApi.references(topicId, onlyRead), [topicId, onlyRead]);
  return (
    <section>
      <div className="route-head">
        <b>参考文献导出</b>
        {refsState.state === "ready" && <span className="route-count">{refsState.data.total} 篇</span>}
        <label className="tag" style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 8 }}>
          <input type="checkbox" checked={onlyRead} onChange={(e) => setRefs(e.target.checked ? "read" : "all")} />仅已读论文
        </label>
        <div className="row" style={{ marginTop: 0, marginLeft: "auto" }}>
          {refsState.state === "ready" && refsState.data.references.bibtex && (
            <button className="ghost sm" onClick={() => void navigator.clipboard.writeText(refsState.data.references.bibtex).then(() => toast("已复制 BibTeX"), () => toast("复制失败"))}>复制 BibTeX</button>
          )}
          {refsState.state === "ready" && refsState.data.references.gbt7714 && (
            <button className="ghost sm" onClick={() => void navigator.clipboard.writeText(refsState.data.references.gbt7714!).then(() => toast("已复制 GB/T 7714"), () => toast("复制失败"))}>复制 GB/T 7714</button>
          )}
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "bibtex", onlyRead), `litgleaner-${topicId}.bib`)}>下载 .bib</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "csl-json", onlyRead), `litgleaner-${topicId}.csl.json`)}>下载 CSL-JSON</button>
          <button className="ghost sm" onClick={() => onDownload(() => topicApi.downloadRefs(topicId, "gbt7714", onlyRead), `litgleaner-${topicId}-gbt7714.txt`)}>下载 GB/T 7714</button>
        </div>
      </div>
      {refsState.state === "loading" && <div className="view-msg"><Wait>正在整理引用…</Wait></div>}
      {refsState.state === "error" && <div className="warnbox">{refsState.message}</div>}
      {refsState.state === "ready" && (
        <>
          <p className="tag">引用完全由学术数据源的原始 DOI / arXiv 元数据生成，模型不参与，避免幻觉文献。</p>
          {refsState.data.needs_verification.length > 0 && (
            <div className="warnbox">
              <div>以下 {refsState.data.needs_verification.length} 篇缺少 DOI 或 arXiv 标识符，未自动写入引用文件，请人工核对：</div>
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
  const toast = useToast();
  const runDownload = (task: () => Promise<Blob>, filename: string) => void task().then(
    (blob) => saveBlob(blob, filename),
    (error: Error) => toast(error.message || "导出失败"),
  );
  return (
    <div>
      <OutlineSection topicId={topicId} />
      <ComparisonSection topicId={topicId} onDownload={runDownload} />
      <ReferencesSection topicId={topicId} onDownload={runDownload} />
    </div>
  );
}
