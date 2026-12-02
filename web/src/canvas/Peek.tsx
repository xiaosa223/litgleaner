import { BookOpen, ChevronLeft, ChevronRight, Link2, Quote, Scissors, X } from "lucide-react";
import { useState, type SyntheticEvent } from "react";
import { useI18n } from "../i18n";
import { navigate } from "../router";
import { paperPageLink } from "../pageLink";
import { useCanvasUi } from "./context";
import { DIRECTED, edgeLabel, nodeText } from "./graph";

export function Peek({ nodeId, onClose, onExcerpt }: { nodeId: string; onClose: () => void; onExcerpt: (paperId: string, quote: string) => void }) {
  const { msg, t, ui: uiLang } = useI18n();
  const ui = useCanvasUi();
  const [cut, setCut] = useState<{ text: string; x: number; y: number } | null>(null);
  const node = ui.view.nodes.find((n) => n.id === nodeId);
  const paper = node?.paper_id ? ui.papers.get(node.paper_id) : undefined;
  if (!node || !paper) return null;
  const related = ui.view.edges.filter((e) => e.source_id === nodeId || e.target_id === nodeId);
  const facts = ui.view.citations.filter((c) => c.citing_paper_id === paper.paper_id || c.cited_paper_id === paper.paper_id)
    .map((c) => c.citing_paper_id === paper.paper_id
      ? t(msg.canvas.peekCites, { title: ui.papers.get(c.cited_paper_id)?.title ?? "" })
      : t(msg.canvas.peekCitedBy, { title: ui.papers.get(c.citing_paper_id)?.title ?? "" }));
  const pick = (event: SyntheticEvent<HTMLElement>) => {
    const selection = window.getSelection();
    const text = selection?.toString().replace(/\s+/g, " ").trim() ?? "";
    if (!text || !selection?.rangeCount) { setCut(null); return; }
    const rect = selection.getRangeAt(0).getBoundingClientRect();
    const host = (event.currentTarget as HTMLElement).closest(".cv-peek")?.getBoundingClientRect();
    setCut({ text, x: rect.left + rect.width / 2 - (host?.left ?? 0), y: rect.top - (host?.top ?? 0) });
  };
  const open = (page: number | null) => navigate(paperPageLink(paper.paper_id, page));
  return (
    <aside className="cv-peek" aria-label={msg.canvas.peekAria}>
      <div className="cv-peek-head">
        <div className="cv-peek-t"><div className="cv-peek-l">{node.kind === "excerpt" ? msg.canvas.outlineKindExcerpt : msg.canvas.outlineKindPaper}</div><div className="cv-peek-title">{paper.title}</div></div>
        <button className="cv-iconbtn" onClick={onClose} aria-label={msg.canvas.peekCloseAria}><X size={16} /></button>
      </div>
      <div className="cv-peek-body">
        <div className="cv-peek-meta">{[paper.authors.join(", "), paper.venue, paper.year].filter(Boolean).join(" · ")}</div>
        {node.kind === "excerpt" && (
          <section><h4><Quote size={12} aria-hidden />{msg.canvas.peekAuthorQuote}</h4><blockquote className="cv-author">{t(msg.canvas.quoteWrap, { quote: node.quote ?? "" })}</blockquote>
            <button className="cv-link" onClick={() => open(node.page)}><BookOpen size={14} aria-hidden />{node.page !== null ? t(msg.canvas.peekOpenReaderPage, { page: node.page + 1 }) : msg.canvas.peekOpenReader}</button></section>
        )}
        {node.kind === "paper" && (
          <section><h4><Quote size={12} aria-hidden />{msg.canvas.peekAbstractTitle}<span className="cv-h-hint">{msg.canvas.peekAbstractHint}</span></h4>
            {paper.abstract ? <div className="cv-abstract" tabIndex={0} aria-label={msg.canvas.peekAbstractAria} onMouseUp={pick} onKeyUp={pick}>{paper.abstract}</div> : <div className="cv-peek-meta">{msg.canvas.peekNoAbstract}</div>}
            <button className="cv-link" onClick={() => open(null)}><BookOpen size={14} aria-hidden />{msg.canvas.peekOpenReader}</button></section>
        )}
        <section><h4>{msg.canvas.peekCanvasLinks}</h4>
          {related.length === 0 && <div className="cv-peek-meta">{msg.canvas.peekNoLinks}</div>}
          {related.map((edge) => {
            const out = edge.source_id === nodeId;
            const other = ui.view.nodes.find((n) => n.id === (out ? edge.target_id : edge.source_id));
            if (!other) return null;
            return <button key={edge.id} className="cv-rel" onClick={() => ui.focusNode(other.id)}>
              <span className={`cv-rel-t t-${edge.type}`}>{out || !DIRECTED.has(edge.type) ? "" : msg.canvas.peekIncomingPrefix}{edgeLabel(edge.type, uiLang)}</span>
              {out ? <ChevronRight size={12} aria-hidden /> : <ChevronLeft size={12} aria-hidden />}<span>{nodeText(other, ui.papers, uiLang).slice(0, 40)}</span></button>;
          })}
        </section>
        {facts.length > 0 && <section><h4><Link2 size={12} aria-hidden />{msg.canvas.peekCitationFacts}</h4>{facts.map((fact) => <div key={fact} className="cv-peek-meta">{fact}</div>)}</section>}
      </div>
      {cut && <button className="cv-cut" style={{ left: cut.x, top: cut.y }} onMouseDown={(e) => e.preventDefault()}
        onClick={() => { onExcerpt(paper.paper_id, cut.text); setCut(null); window.getSelection()?.removeAllRanges(); }}><Scissors size={14} aria-hidden />{msg.canvas.peekClipBtn}</button>}
    </aside>
  );
}
