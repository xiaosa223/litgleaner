// 文库查询由服务端完成，已读、放弃和只有笔记的论文都保留在这里（第 12.8 节）。
import { ArrowUpRight, Library as LibraryIcon, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { identifiedFromAliases } from "../ConceptTip";
import { doiUrl } from "../identify";
import { paths, useQueryField, updateQuery } from "../router";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { StatusFilter } from "../library";
import { PaperRow, libraryStatusLabel } from "../PaperCard";
import type { ImportantWork } from "../topicExport";
import type { LibraryItem, LibraryPage } from "../types";
import { SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { useIndicator } from "../useMotion";
import { Wait } from "../Wait";

type LibraryView = "papers" | "foundations";
const VIEWS: LibraryView[] = ["papers", "foundations"];
const FILTERS: StatusFilter[] = ["all", "reading", "queued", "new", "read", "abandoned"];
const PAGE_SIZE = 50;

function WorkCard({ work, onAdded }: { work: ImportantWork; onAdded: () => void }) {
  const { msg, t } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const doi = work.target.aliases.find((a) => a.scheme === "doi")?.value;
  const identifiable = !work.target.paper_id ? identifiedFromAliases(work.target.aliases) : null;
  const title = work.target.title || (doi ? `doi:${doi}` : msg.library.untitledWork);

  const add = async () => {
    if (!identifiable || busy) return;
    setBusy(true);
    try {
      await api.addPaper(identifiable);
      toast(msg.library.addedToast);
      onAdded();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.library.addFailedToast);
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="pcard">
      <div className="pcard-top">
        <h3 className="pcard-title">
          {work.target.paper_id
            ? <SpaLink className="title-link" href={paths.paper(work.target.paper_id)}>{title}</SpaLink>
            : title}
        </h3>
        <span className="badge b-state">{t(msg.library.citedByCount, { n: work.citing_count })}</span>
      </div>
      <div className="pcard-actions" style={{ marginTop: 8 }}>
        {work.target.paper_id && (
          <SpaLink className="ghost sm" href={paths.paper(work.target.paper_id)}>
            {msg.library.openInLibrary} <ArrowUpRight size={12} aria-hidden />
          </SpaLink>
        )}
        {identifiable && (
          <button type="button" className="primary sm" disabled={busy} onClick={() => void add()}>
            <Plus size={12} aria-hidden />{busy ? msg.library.adding : msg.library.addToLibrary}
          </button>
        )}
        {doi && (
          <a className="link" href={doiUrl(doi)} target="_blank" rel="noopener noreferrer">
            doi:{doi} <ArrowUpRight size={12} aria-hidden />
          </a>
        )}
      </div>
      {work.citing_papers.length > 0 && (
        <div className="tag" style={{ marginTop: 8, lineHeight: 1.6 }}>
          {msg.library.citingPapersLabel}
          {work.citing_papers.map((support, idx) => (
            <span key={support.paper.paper_id}>
              {idx > 0 ? msg.library.listSeparator : ""}
              <SpaLink className="link" href={paths.paper(support.paper.paper_id)}>{support.paper.title}</SpaLink>
            </span>
          ))}
        </div>
      )}
    </article>
  );
}

function ImportantWorksTab({ version, onAdded }: { version: number; onAdded: () => void }) {
  const { msg, t } = useI18n();
  const [extra, setExtra] = useState<ImportantWork[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const toast = useToast();
  const [state, reload] = useAsync((signal?: AbortSignal) => api.importantWorks(50, 0, signal), [version]);
  useEffect(() => { setExtra([]); }, [state]);

  if (state.state === "loading") return <div className="view-msg"><Wait>{msg.library.loadingImportant}</Wait></div>;
  if (state.state === "error") {
    return <div className="view-msg" role="alert">{state.message} <button onClick={reload}>{msg.common.retry}</button></div>;
  }
  const data = state.data;
  const works = [...data.works, ...extra];

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const next = await api.importantWorks(50, works.length);
      setExtra((prev) => [...prev, ...next.works]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.library.importantLoadFailed);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <div>
      <p className="tag" style={{ marginTop: 8 }}>
        {t(msg.library.importantIntro, { size: data.library_size, threshold: data.threshold })}
      </p>
      {works.length === 0 ? (
        <div className="empty">
          <span className="ico"><LibraryIcon size={20} aria-hidden /></span>
          <h2>{msg.library.emptyImportantTitle}</h2>
          <p>{msg.library.emptyImportantBody}</p>
        </div>
      ) : (
        <div className="work-list">
          {works.map((work, idx) => (
            <WorkCard key={work.target.paper_id ?? `${idx}-${work.target.title ?? ""}`} work={work} onAdded={() => { onAdded(); reload(); }} />
          ))}
        </div>
      )}
      {works.length < data.total && (
        <button type="button" className="ghost" style={{ marginTop: 12 }} disabled={loadingMore} onClick={() => void loadMore()}>
          {loadingMore ? <Wait inButton>{msg.common.loading}</Wait> : msg.library.loadMore}
        </button>
      )}
    </div>
  );
}

export function Library({ onAdd }: { onAdd: () => void }) {
  const { msg, t } = useI18n();
  const statusLabel = (s: StatusFilter) => (
    s === "all" ? msg.library.allLabel
    : s === "queued" ? msg.library.statusQueued
    : s === "reading" ? msg.library.statusReading
    : s === "read" ? msg.library.statusRead
    : s === "abandoned" ? msg.library.statusDropped
    : libraryStatusLabel(s, msg)
  );
  const [view, setView] = useQueryField<LibraryView>("view", "papers", VIEWS, "push");
  const [status] = useQueryField<StatusFilter>("status", "all", FILTERS);
  const [topic_id] = useQueryField<string>("topic", "");
  const [q] = useQueryField<string>("q", "");
  const [depth, setDepth] = useQueryField<string>("pages", "1");
  const pages = Math.max(1, Number.parseInt(depth, 10) || 1);
  const [version, setVersion] = useState(0);
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [page, setPage] = useState<LibraryPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const cache = useRef({ key: "", offset: 0, items: [] as LibraryItem[], total: Infinity });
  const tabsRef = useIndicator<HTMLDivElement>();
  const loadFailedRef = useRef(msg.library.loadFailed);
  loadFailedRef.current = msg.library.loadFailed;

  useEffect(() => {
    if (view !== "papers") return;
    const controller = new AbortController();
    const key = JSON.stringify([status, topic_id, q, version]);
    const reset = key !== cache.current.key || cache.current.offset > pages * PAGE_SIZE;
    if (reset) {
      cache.current = { key, offset: 0, items: [], total: Infinity };
      setItems([]);
    }
    setLoading(true);
    setError(null);
    const load = async () => {
      const state = cache.current;
      while (state.offset < Math.min(pages * PAGE_SIZE, state.total)) {
        const result = await api.library({ status, topic_id, q, limit: PAGE_SIZE, offset: state.offset }, controller.signal);
        if (controller.signal.aborted) return;
        state.offset += PAGE_SIZE;
        state.total = result.total;
        const known = new Set(state.items.map(item => item.paper_id));
        state.items = [...state.items, ...result.items.filter(item => !known.has(item.paper_id))];
        setPage(result);
        setItems(state.items);
        if (!result.items.length) break;
      }
    };
    const timer = window.setTimeout(() => {
      load().catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : loadFailedRef.current);
      }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, q ? 180 : 0);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [view, status, topic_id, q, pages, version]);

  const filters = { status, topic_id, q };
  const change = (next: Record<string, string>) => updateQuery({ ...next, pages: null }, "q" in next ? "replace" : "push");
  const reload = () => setVersion(v => v + 1);
  const topics = page?.topics ?? [];

  return (
    <div className="screen-in">
      <div className="screen-head"><h1>{msg.library.title}</h1><span className="sub">{msg.library.subtitle}</span></div>
      <div className="subtabs" role="tablist" ref={tabsRef}>
        <button role="tab" aria-selected={view === "papers"} onClick={() => setView("papers")}>{msg.library.tabAll}</button>
        <button role="tab" aria-selected={view === "foundations"} onClick={() => setView("foundations")}>{msg.library.tabImportant}</button>
      </div>
      {view === "foundations" ? (
        <ImportantWorksTab version={version} onAdded={reload} />
      ) : (
        <>
          <div className="filters" role="group" aria-label={msg.library.statusAll}>
            {FILTERS.map((s) => (
              <button key={s} className="filter" aria-pressed={filters.status === s} onClick={() => change({ status: s })}>
                {statusLabel(s)}{page && <span className="n">{page.counts[s]}</span>}
              </button>
            ))}
            {topics.length > 0 && (
              <select className="pick" aria-label={msg.topics.title} value={filters.topic_id} onChange={(e) => change({ topic: e.target.value })}>
                <option value="">{msg.library.allTopics}</option>
                {topics.map((topic) => <option key={topic.id} value={topic.id}>{topic.name}</option>)}
              </select>
            )}
            <input className="field" type="search" placeholder={msg.library.searchPlaceholder} aria-label={msg.library.searchPlaceholder} maxLength={300}
              value={filters.q} onChange={(e) => change({ q: e.target.value })} />
          </div>
          {error && <div className="view-msg" role="alert">{error} <button onClick={() => setVersion((v) => v + 1)}>{msg.common.retry}</button></div>}
          {loading && items.length === 0 && <div className="view-msg"><Wait>{msg.common.loading}</Wait></div>}
          {!loading && !error && items.length === 0 && (
            <div className="empty">
              <span className="ico"><LibraryIcon size={20} aria-hidden /></span>
              <h2>{filters.status === "all" && !filters.topic_id && !filters.q ? msg.library.emptyLibrary : msg.library.emptyFiltered}</h2>
              <p>{msg.library.subtitle}</p>
              <button className="primary" onClick={onAdd}>{msg.library.addPaper}</button>
            </div>
          )}
          {items.map((item) => <PaperRow key={item.paper_id} item={item} onChange={reload} />)}
          {page && items.length > 0 && <p className="quiet">{t(msg.library.shownOfTotal, { shown: items.length, total: page.total })}</p>}
          {page && items.length < page.total && !error && (
            <button className="ghost" disabled={loading} onClick={() => setDepth(String(pages + 1))}>
              {loading ? <Wait inButton>{msg.common.loading}</Wait> : msg.library.loadMore}
            </button>
          )}
        </>
      )}
    </div>
  );
}
