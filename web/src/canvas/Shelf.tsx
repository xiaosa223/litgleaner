import { FileText, Library, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { Wait } from "../Wait";
import { PAPER_DRAG } from "./drag";

interface ShelfPaper { paper_id: string; title: string; year: string | null; has_pdf: boolean }

function year(published: string | null): string | null {
  return published ? published.slice(0, 4) : null;
}

export function Shelf({ topicId, onCanvas, onAdd, onFind }: {
  topicId: string; onCanvas: ReadonlySet<string>; onAdd: (paperId: string) => void; onFind: (paperId: string) => void;
}) {
  const { msg, t } = useI18n();
  const [topic, setTopic] = useState<ShelfPaper[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<ShelfPaper[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const msgRef = useRef(msg.canvas);
  msgRef.current = msg.canvas;
  const formatRef = useRef(t);
  formatRef.current = t;

  useEffect(() => {
    let alive = true;
    Promise.all([api.recommendations(topicId, 0, 100), api.library({ topic_id: topicId, limit: 200 })])
      .then(([recommended, library]) => {
        if (!alive) return;
        const seen = new Map<string, ShelfPaper>();
        for (const item of [...library.items, ...recommended.items]) {
          if (!seen.has(item.paper_id)) seen.set(item.paper_id, { paper_id: item.paper_id, title: item.title, year: year(item.published_at), has_pdf: item.has_pdf });
        }
        setTopic([...seen.values()]);
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : msgRef.current.shelfLoadFailed));
    return () => { alive = false; };
  }, [topicId]);

  useEffect(() => {
    const q = query.trim();
    setSearchError(null);
    if (q.length < 2) { setHits(null); return; }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api.search(q, controller.signal).then((result) => {
        const seen = new Map<string, ShelfPaper>();
        for (const hit of result.hits) if (hit.paper_id && hit.kind !== "canvas" && !seen.has(hit.paper_id)) seen.set(hit.paper_id, { paper_id: hit.paper_id, title: hit.title, year: null, has_pdf: false });
        setHits([...seen.values()]);
      }).catch((e: unknown) => {
        if (!(e instanceof DOMException && e.name === "AbortError")) {
          setSearchError(e instanceof Error ? formatRef.current(msgRef.current.shelfSearchFailedWith, { message: e.message }) : msgRef.current.shelfSearchFailed);
        }
      });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query]);

  const local = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (topic ?? []).filter((p) => !q || p.title.toLowerCase().includes(q));
  }, [topic, query]);

  const item = (paper: ShelfPaper) => {
    const on = onCanvas.has(paper.paper_id);
    const body = (
      <>
        <FileText size={14} aria-hidden className="cv-faint" />
        <div className="cv-sp-main"><div className="cv-sp-title">{paper.title}</div>
          <div className="cv-sp-meta">{[paper.year, on ? msg.canvas.shelfOnCanvas : null].filter(Boolean).join(" · ")}</div></div>
      </>
    );
    if (on) return <button key={paper.paper_id} className="cv-sp on" onClick={() => onFind(paper.paper_id)} title={msg.canvas.shelfFindTitle}>{body}</button>;
    return (
      <div key={paper.paper_id} className="cv-sp" draggable title={msg.canvas.shelfDragTitle}
        onDragStart={(e) => { e.dataTransfer.setData(PAPER_DRAG, paper.paper_id); e.dataTransfer.effectAllowed = "copy"; }}>
        {body}
        <button className="cv-sp-add" onClick={() => onAdd(paper.paper_id)} aria-label={t(msg.canvas.shelfPlaceAria, { title: paper.title })}><Plus size={14} /></button>
      </div>
    );
  };

  const extra = (hits ?? []).filter((h) => !local.some((p) => p.paper_id === h.paper_id));
  return (
    <aside className="cv-shelf" aria-label={msg.canvas.shelfAria}>
      <div className="cv-shelf-head">
        <div className="cv-shelf-title"><Library size={14} aria-hidden />{msg.canvas.shelfTitle}</div>
        <label className="cv-find"><Search size={14} aria-hidden /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={msg.canvas.shelfSearchPlaceholder} aria-label={msg.canvas.shelfSearchAria} /></label>
      </div>
      <div className="cv-shelf-list">
        {error && <div className="cv-shelf-msg">{error}</div>}
        {searchError && <div className="cv-shelf-msg" role="alert">{searchError}</div>}
        {!error && topic === null && <div className="cv-shelf-msg"><Wait>{msg.common.loading}</Wait></div>}
        {topic !== null && <div className="cv-shelf-sec">{t(msg.canvas.shelfTopicSection, { n: local.length })}</div>}
        {local.map(item)}
        {topic !== null && local.length === 0 && !query && <div className="cv-shelf-msg">{msg.canvas.shelfEmpty}</div>}
        {extra.length > 0 && <div className="cv-shelf-sec">{msg.canvas.shelfLibraryResults}</div>}
        {extra.map(item)}
      </div>
    </aside>
  );
}
