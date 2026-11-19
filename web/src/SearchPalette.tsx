// 全局检索走服务端 FTS5：论文、全文、笔记、高亮和提取摘要；页面入口始终可查。
import { Search } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "./api";
import { navigate, paths, useQueryField } from "./router";
import { paletteHits, type PaletteHit } from "./search";
import { Modal, useToast } from "./ui";
import { Wait } from "./Wait";

const PAGES: PaletteHit[] = [
  ["今天", paths.today], ["课题", paths.topics], ["文库", paths.library], ["知识库", paths.knowledge], ["对话", paths.chat], ["设置", paths.settings],
].map(([title, go]) => ({ key: `page-${go}`, group: "页面", title, meta: "", go, conceptId: null }));

type SearchState = { query: string; hits: PaletteHit[] } & (
  | { state: "loading" | "ready" }
  | { state: "error"; message: string }
);

function TrackButton({ conceptId, name }: { conceptId: string; name: string }) {
  const toast = useToast();
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const track = async () => {
    setState("busy");
    try {
      await api.setStance(conceptId, "track");
      setState("done");
    } catch (cause) {
      setState("idle");
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
    }
  };
  return (
    <button className="pal-track" disabled={state !== "idle"} aria-label={`把 ${name} 加入要学`} onClick={() => void track()}>
      {state === "done" ? "已加入" : "要学"}
    </button>
  );
}

export function SearchPalette({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useQueryField<string>("term", "");
  const [hit, setHit] = useQueryField<string>("hit", "0");
  const active = Math.max(0, Number.parseInt(hit, 10) || 0);
  const setActive = (i: number) => setHit(String(i));
  const [result, setResult] = useState<SearchState>({ state: "ready", query: "", hits: [] });
  const list = useRef<HTMLDivElement>(null);
  const q = query.trim();

  useEffect(() => {
    if (!q) return;
    const controller = new AbortController();
    let alive = true;
    setResult({ state: "loading", query: q, hits: [] });
    const timer = window.setTimeout(() => {
      api.search(q, controller.signal).then((data) => {
        if (alive) setResult({ state: "ready", query: q, hits: paletteHits(data.hits) });
      }, (error: unknown) => {
        if (alive) setResult({ state: "error", query: q, hits: [], message: error instanceof Error ? error.message : "检索失败" });
      });
    }, 180);
    return () => { alive = false; controller.abort(); window.clearTimeout(timer); };
  }, [q]);

  const current = q && result.query === q ? result : null;
  const loading = Boolean(q) && (!current || current.state === "loading");
  const hits = q ? [...(current?.hits ?? []), ...PAGES.filter((page) => page.title.includes(q))] : PAGES;
  const index = Math.min(active, Math.max(hits.length - 1, 0));
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [current, index]);
  const open = (hit: PaletteHit | undefined) => {
    if (!hit) return;
    navigate(hit.go);
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown") { event.preventDefault(); setActive((index + 1) % Math.max(hits.length, 1)); }
    if (event.key === "ArrowUp") { event.preventDefault(); setActive((index - 1 + hits.length) % Math.max(hits.length, 1)); }
    if (event.key === "Enter") open(hits[index]);
  };

  return (
    <Modal onClose={onClose} title="搜索" width={600} top bare>
      <div className="pal-input"><Search size={17} aria-hidden />
      <input autoFocus type="search" aria-label="搜索" placeholder="搜论文、全文、笔记，或输入页面名" maxLength={300} value={query}
        onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onKey} /></div>
      <div ref={list} className="pal-list" role="listbox" aria-label="搜索结果" aria-busy={loading}>
        {loading && <div className="empty" style={{ padding: 24 }}><p><Wait>正在检索…</Wait></p></div>}
        {current?.state === "error" && <div className="empty" role="alert" style={{ padding: 24 }}><p>{current.message}</p></div>}
        {!loading && current?.state !== "error" && hits.length === 0 && <div className="empty" style={{ padding: 24 }}><p>没有找到“{q}”。</p></div>}
        {hits.map((hit, i) => (
          <div key={hit.key}>
            {(i === 0 || hits[i - 1].group !== hit.group) && <div className="pal-group">{hit.group}</div>}
            <div className="pal-row">
              <button className="pal-item" role="option" aria-selected={i === index} onMouseEnter={() => setActive(i)} onClick={() => { setActive(i); open(hit); }}>
                <span className="t">{hit.title}</span><span className="m">{hit.meta}</span>
              </button>
              {hit.conceptId && <TrackButton conceptId={hit.conceptId} name={hit.title} />}
            </div>
          </div>
        ))}
      </div>
      <div className="pal-foot"><span><kbd>↑</kbd> <kbd>↓</kbd> 选择</span><span><kbd>Enter</kbd> 打开</span><span><kbd>Esc</kbd> 关闭</span><span style={{ marginLeft: "auto" }}>范围：论文、全文、笔记、高亮、提取摘要</span></div>
    </Modal>
  );
}
