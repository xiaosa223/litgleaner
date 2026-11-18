import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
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

export function KnowledgePending({ version, onChanged }: { version: number; onChanged: () => void }) {
  const [loaded] = useAsync((signal?: AbortSignal) => api.pendingConcepts(0, PAPERS_PER_PAGE, signal), [version]);
  const [extra, setExtra] = useState<PendingPaper[]>([]);
  const toast = useToast();
  useEffect(() => setExtra([]), [loaded]);
  if (loaded.state !== "ready" || loaded.data.papers === 0) return null;
  const page: PendingPage = loaded.data;
  const papers = [...page.items, ...extra];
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
      <h2 className="block-title">待整理 <span className="block-sub">{page.papers} 篇论文带来 {page.concepts} 个概念</span></h2>
      <p className="tag kb-hint">读过的论文里的核心和前置概念。挑要学的，其余可以不管，不用清空。</p>
      {papers.map((paper) => <PaperGroup key={paper.paper_id} paper={paper} onChanged={onChanged} />)}
      {hasMore({ total: page.papers, limit: page.limit, offset: 0 }, papers.length) && (
        <button className="ghost" onClick={() => void more()}>再看 {Math.min(PAPERS_PER_PAGE, page.papers - papers.length)} 篇</button>
      )}
    </div>
  );
}
