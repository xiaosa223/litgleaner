// 文库查询由服务端完成，已读、放弃和只有笔记的论文都保留在这里（第 12.8 节）。
import { Library as LibraryIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useQueryField, updateQuery } from "../router";
import { api } from "../api";
import type { StatusFilter } from "../library";
import { PaperRow, STATUS_LABEL } from "../PaperCard";
import type { LibraryItem, LibraryPage } from "../types";
import { Wait } from "../Wait";

const FILTERS: StatusFilter[] = ["all", "reading", "queued", "new", "read", "abandoned"];
const label = (status: StatusFilter) => (status === "all" ? "全部" : STATUS_LABEL[status]);
const PAGE_SIZE = 50;

export function Library({ onAdd }: { onAdd: () => void }) {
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

  useEffect(() => {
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
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "文库加载失败");
      }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, q ? 180 : 0);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [status, topic_id, q, pages, version]);

  const filters = { status, topic_id, q };
  const change = (next: Record<string, string>) => updateQuery({ ...next, pages: null }, "q" in next ? "replace" : "push");
  const reload = () => setVersion(v => v + 1);
  const topics = page?.topics ?? [];

  return (
    <div className="screen-in">
      <div className="screen-head"><h1>文库</h1><span className="sub">读过、在读和待读的论文</span></div>
      <div className="filters" role="group" aria-label="按状态筛选">
        {FILTERS.map((status) => (
          <button key={status} className="filter" aria-pressed={filters.status === status} onClick={() => change({ status })}>
            {label(status)}{page && <span className="n">{page.counts[status]}</span>}
          </button>
        ))}
        {topics.length > 0 && (
          <select className="pick" aria-label="按课题筛选" value={filters.topic_id} onChange={(e) => change({ topic: e.target.value })}>
            <option value="">全部课题</option>
            {topics.map((topic) => <option key={topic.id} value={topic.id}>{topic.name}</option>)}
          </select>
        )}
        <input className="field" type="search" placeholder="筛选标题、作者、出处、DOI" aria-label="筛选文库" maxLength={300}
          value={filters.q} onChange={(e) => change({ q: e.target.value })} />
      </div>
      {error && <div className="view-msg" role="alert">{error} <button onClick={() => setVersion((v) => v + 1)}>重试</button></div>}
      {loading && items.length === 0 && <div className="view-msg"><Wait>正在加载…</Wait></div>}
      {!loading && !error && items.length === 0 && (
        <div className="empty">
          <span className="ico"><LibraryIcon size={20} aria-hidden /></span>
          <h2>{filters.status === "all" && !filters.topic_id && !filters.q ? "文库还是空的" : "没有符合条件的论文"}</h2>
          <p>添加的论文、阅读记录、笔记和高亮都会留在文库里。</p>
          <button className="primary" onClick={onAdd}>添加论文</button>
        </div>
      )}
      {items.map((item) => <PaperRow key={item.paper_id} item={item} onChange={reload} />)}
      {page && items.length > 0 && <p className="quiet">已显示 {items.length} / {page.total} 篇</p>}
      {page && items.length < page.total && !error && (
        <button className="ghost" disabled={loading} onClick={() => setDepth(String(pages + 1))}>
          {loading ? <Wait inButton>正在加载…</Wait> : "加载更多"}
        </button>
      )}
    </div>
  );
}
