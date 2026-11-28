import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { useI18n } from "../i18n";
import { hasMore, kindLabel, ROLE_LABEL, translation, type PendingPage, type PendingPaper } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";

const PAPERS_PER_PAGE = 5;

function PaperGroup({ paper, onChanged }: { paper: PendingPaper; onChanged: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const dismissRest = async () => {
    setBusy(true);
    try {
      await api.dismissPending(paper.paper_id);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
    } finally {
      setBusy(false);
    }
  };
  const hidden = paper.total - paper.concepts.length;
  return (
    <section className="pending-paper" aria-label={`《${paper.title}》带来的概念`}>
      <SpaLink className="pending-title" href={paperPageLink(paper.paper_id, null)}>《{paper.title}》<ArrowUpRight size={12} aria-hidden /></SpaLink>
      <ul className="pending-list">
        {paper.concepts.map((concept) => (
          <li key={concept.concept_id} className="pending-row">
            <div className="pending-name">
              <b>{concept.name}</b>
              {translation(concept) && <span className="z">{translation(concept)}</span>}
              <span className="role">{ROLE_LABEL[concept.role]}</span>
              <span className="role">{kindLabel(concept.kind)}</span>
            </div>
            {concept.definition && (
              <div className="pending-def"><span className="badge b-author">作者原话</span> {concept.definition.quote}</div>
            )}
            <ConceptStance conceptId={concept.concept_id} status="pending" name={concept.name} onChanged={onChanged} />
          </li>
        ))}
      </ul>
      <div className="pending-foot">
        {hidden > 0 && <span className="tag">还有 {hidden} 个，处理完上面的会接着显示</span>}
        <button className="link-btn" disabled={busy} onClick={() => void dismissRest()}>其余都不用记</button>
      </div>
    </section>
  );
}

export function KnowledgePending({ version, firstUse = false, onChanged }: { version: number; firstUse?: boolean; onChanged: () => void }) {
  const { msg, t } = useI18n();
  const [loaded] = useAsync((signal?: AbortSignal) => api.pendingConcepts(0, PAPERS_PER_PAGE, signal), [version]);
  const [extra, setExtra] = useState<PendingPaper[]>([]);
  const [checklistOpen, setChecklistOpen] = useState(false);
  const [autoOpened, setAutoOpened] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [dismissBusy, setDismissBusy] = useState(false);
  const toast = useToast();
  useEffect(() => { setExtra([]); setSelected(new Set()); }, [loaded]);
  useEffect(() => {
    if (firstUse && !autoOpened && loaded.state === "ready" && loaded.data.concepts > 0) {
      setChecklistOpen(true);
      setAutoOpened(true);
    }
  }, [firstUse, autoOpened, loaded]);
  if (loaded.state !== "ready" || loaded.data.papers === 0) return null;
  const page: PendingPage = loaded.data;
  const papers = [...page.items, ...extra];
  const allLoaded = papers.flatMap((paper) => paper.concepts);
  const toggleConcept = (id: string) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  });
  const dismissAll = async () => {
    if (dismissBusy) return;
    setDismissBusy(true);
    try {
      const res = await api.dismissAllPending();
      toast(t(msg.knowledge.dismissAllDone, { n: res.dismissed }));
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "操作失败，请重试");
    } finally {
      setDismissBusy(false);
    }
  };
  const markSelectedKnown = async () => {
    const ids = [...selected];
    if (ids.length === 0 || bulkBusy) return;
    setBulkBusy(true);
    try {
      await Promise.all(ids.map((id) => api.setMastery(id, 2)));
      toast(`已将 ${ids.length} 个概念标为已懂`);
      setSelected(new Set());
      setChecklistOpen(false);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "批量标记失败");
    } finally {
      setBulkBusy(false);
    }
  };
  const more = async () => {
    try {
      const next = await api.pendingConcepts(papers.length, PAPERS_PER_PAGE);
      setExtra((items) => [...items, ...next.items]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没有加载出来，请重试");
    }
  };
  return (
    <div className="kb-block">
      <div className="row" style={{ marginTop: 0, justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <h2 className="block-title" style={{ margin: 0 }}>待整理 <span className="block-sub">{page.papers} 篇论文带来 {page.concepts} 个概念</span></h2>
        <div className="row" style={{ marginTop: 0, gap: 6 }}>
          <button type="button" className="ghost sm" onClick={() => setChecklistOpen((v) => !v)}>
            {checklistOpen ? "收起批量勾选" : "批量勾选已懂概念"}
          </button>
          <button type="button" className="ghost sm" disabled={dismissBusy} onClick={() => void dismissAll()}>
            {msg.knowledge.dismissAllPending}
          </button>
        </div>
      </div>
      <p className="tag kb-hint">只筛选已读有定义核心概念、跨论文重复概念或你记过笔记页面的概念，其余单篇术语留在全局检索中。</p>
      {checklistOpen && (
        <div className="pending-bulk" role="region" aria-label="首次使用熟悉概念清单">
          <div className="tag">先勾出你本来就熟悉的概念，导读里会少讲：</div>
          <div className="pending-bulk-list">
            {allLoaded.map((concept) => {
              const zh = translation(concept);
              return (
                <label key={concept.concept_id} className="pending-check">
                  <input type="checkbox" checked={selected.has(concept.concept_id)} disabled={bulkBusy}
                    onChange={() => toggleConcept(concept.concept_id)} />
                  <span>{concept.name}{zh ? `（${zh}）` : ""}</span>
                </label>
              );
            })}
          </div>
          <div className="row" style={{ marginTop: 4 }}>
            <button type="button" className="primary sm" disabled={selected.size === 0 || bulkBusy} onClick={() => void markSelectedKnown()}>
              {bulkBusy ? "保存中…" : `选中的标为已懂 (${selected.size})`}
            </button>
            <button type="button" className="ghost sm" disabled={bulkBusy} onClick={() => setSelected(new Set(allLoaded.map((c) => c.concept_id)))}>全选本页</button>
            <button type="button" className="ghost sm" disabled={bulkBusy} onClick={() => setChecklistOpen(false)}>取消</button>
          </div>
        </div>
      )}
      {papers.map((paper) => <PaperGroup key={paper.paper_id} paper={paper} onChanged={onChanged} />)}
      {hasMore({ total: page.papers, limit: page.limit, offset: 0 }, papers.length) && (
        <button className="ghost" onClick={() => void more()}>再看 {Math.min(PAPERS_PER_PAGE, page.papers - papers.length)} 篇</button>
      )}
    </div>
  );
}
