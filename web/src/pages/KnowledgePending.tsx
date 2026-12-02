import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { useI18n } from "../i18n";
import { conceptRoleLabel, hasMore, kindLabel, translation, type PendingPage, type PendingPaper } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";

const PAPERS_PER_PAGE = 5;

function PaperGroup({ paper, onChanged }: { paper: PendingPaper; onChanged: () => void }) {
  const { msg, t, ui } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const dismissRest = async () => {
    setBusy(true);
    try {
      await api.dismissPending(paper.paper_id);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    } finally {
      setBusy(false);
    }
  };
  const hidden = paper.total - paper.concepts.length;
  return (
    <section className="pending-paper" aria-label={t(msg.knowledge.pendingPaperAria, { title: paper.title })}>
      <SpaLink className="pending-title" href={paperPageLink(paper.paper_id, null)}>{t(msg.knowledge.paperWrap, { title: paper.title })}<ArrowUpRight size={12} aria-hidden /></SpaLink>
      <ul className="pending-list">
        {paper.concepts.map((concept) => (
          <li key={concept.concept_id} className="pending-row">
            <div className="pending-name">
              <b>{concept.name}</b>
              {translation(concept) && <span className="z">{translation(concept)}</span>}
              <span className="role">{conceptRoleLabel(concept.role, ui)}</span>
              <span className="role">{kindLabel(concept.kind, ui)}</span>
            </div>
            {concept.definition && (
              <div className="pending-def"><span className="badge b-author">{msg.common.authorQuote}</span> {concept.definition.quote}</div>
            )}
            <ConceptStance conceptId={concept.concept_id} status="pending" name={concept.name} onChanged={onChanged} />
          </li>
        ))}
      </ul>
      <div className="pending-foot">
        {hidden > 0 && <span className="tag">{t(msg.knowledge.pendingMoreCount, { n: hidden })}</span>}
        <button className="link-btn" disabled={busy} onClick={() => void dismissRest()}>{msg.knowledge.dismissRestBtn}</button>
      </div>
    </section>
  );
}

export function KnowledgePending({ version, firstUse = false, onChanged }: { version: number; firstUse?: boolean; onChanged: () => void }) {
  const { msg, t, ui } = useI18n();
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
      toast(cause instanceof Error ? cause.message : msg.knowledge.actionRetryFailed);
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
      toast(t(msg.knowledge.bulkMarkedToast, { n: ids.length }));
      setSelected(new Set());
      setChecklistOpen(false);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.knowledge.bulkMarkFailed);
    } finally {
      setBulkBusy(false);
    }
  };
  const more = async () => {
    try {
      const next = await api.pendingConcepts(papers.length, PAPERS_PER_PAGE);
      setExtra((items) => [...items, ...next.items]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.knowledge.loadFailedRetry);
    }
  };
  return (
    <div className="kb-block">
      <div className="row" style={{ marginTop: 0, justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <h2 className="block-title" style={{ margin: 0 }}>{msg.knowledge.pendingTitle} <span className="block-sub">{t(msg.knowledge.pendingSummary, { papers: page.papers, concepts: page.concepts })}</span></h2>
        <div className="row" style={{ marginTop: 0, gap: 6 }}>
          <button type="button" className="ghost sm" onClick={() => setChecklistOpen((v) => !v)}>
            {checklistOpen ? msg.knowledge.bulkCollapse : msg.knowledge.bulkOpen}
          </button>
          <button type="button" className="ghost sm" disabled={dismissBusy} onClick={() => void dismissAll()}>
            {msg.knowledge.dismissAllPending}
          </button>
        </div>
      </div>
      <p className="tag kb-hint">{msg.knowledge.pendingHint}</p>
      {checklistOpen && (
        <div className="pending-bulk" role="region" aria-label={msg.knowledge.bulkChecklistAria}>
          <div className="tag">{msg.knowledge.bulkChecklistPrompt}</div>
          <div className="pending-bulk-list">
            {allLoaded.map((concept) => {
              const zh = translation(concept);
              return (
                <label key={concept.concept_id} className="pending-check">
                  <input type="checkbox" checked={selected.has(concept.concept_id)} disabled={bulkBusy}
                    onChange={() => toggleConcept(concept.concept_id)} />
                  <span>{concept.name}{zh ? (ui === "en" ? ` (${zh})` : `（${zh}）`) : ""}</span>
                </label>
              );
            })}
          </div>
          <div className="row" style={{ marginTop: 4 }}>
            <button type="button" className="primary sm" disabled={selected.size === 0 || bulkBusy} onClick={() => void markSelectedKnown()}>
              {bulkBusy ? msg.common.saving : t(msg.knowledge.bulkMarkBtn, { n: selected.size })}
            </button>
            <button type="button" className="ghost sm" disabled={bulkBusy} onClick={() => setSelected(new Set(allLoaded.map((c) => c.concept_id)))}>{msg.knowledge.bulkSelectAll}</button>
            <button type="button" className="ghost sm" disabled={bulkBusy} onClick={() => setChecklistOpen(false)}>{msg.common.cancel}</button>
          </div>
        </div>
      )}
      {papers.map((paper) => <PaperGroup key={paper.paper_id} paper={paper} onChanged={onChanged} />)}
      {hasMore({ total: page.papers, limit: page.limit, offset: 0 }, papers.length) && (
        <button className="ghost" onClick={() => void more()}>{t(msg.knowledge.showMorePapers, { n: Math.min(PAPERS_PER_PAGE, page.papers - papers.length) })}</button>
      )}
    </div>
  );
}
