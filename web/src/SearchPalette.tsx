// 全局检索走服务端 FTS5：论文、全文、笔记、高亮和提取摘要；页面入口始终可查。
import { Search } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "./api";
import { navigate, paths, useQueryField } from "./router";
import { paletteHits, type PaletteHit } from "./search";
import { Modal, useToast } from "./ui";
import { useI18n } from "./i18n";
import { Wait } from "./Wait";

type SearchState = { query: string; hits: PaletteHit[] } & (
  | { state: "loading" | "ready" }
  | { state: "error"; message: string }
);

function TrackButton({ conceptId, name }: { conceptId: string; name: string }) {
  const toast = useToast();
  const { msg, t } = useI18n();
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const track = async () => {
    setState("busy");
    try {
      await api.setStance(conceptId, "track");
      setState("done");
    } catch (cause) {
      setState("idle");
      toast(cause instanceof Error ? cause.message : msg.nav.saveRetry);
    }
  };
  return (
    <button className="pal-track" disabled={state !== "idle"} aria-label={t(msg.nav.trackAria, { name })} onClick={() => void track()}>
      {state === "done" ? msg.nav.tracked : msg.nav.track}
    </button>
  );
}

export function SearchPalette({ onClose }: { onClose: () => void }) {
  const { ui, msg, t } = useI18n();
  const pages: PaletteHit[] = [
    [msg.nav.today, paths.today], [msg.nav.topics, paths.topics], [msg.nav.library, paths.library],
    [msg.nav.knowledge, paths.knowledge], [msg.nav.settings, paths.settings],
  ].map(([title, go]) => ({ key: `page-${go}`, group: msg.nav.pagesGroup, title, meta: "", go, conceptId: null }));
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
        if (alive) setResult({ state: "ready", query: q, hits: paletteHits(data.hits, ui) });
      }, (error: unknown) => {
        if (alive) setResult({ state: "error", query: q, hits: [], message: error instanceof Error ? error.message : msg.nav.searchFailed });
      });
    }, 180);
    return () => { alive = false; controller.abort(); window.clearTimeout(timer); };
  }, [msg.nav.searchFailed, q, ui]);

  const current = q && result.query === q ? result : null;
  const loading = Boolean(q) && (!current || current.state === "loading");
  const lowerQ = q.toLowerCase();
  const hits = q ? [...(current?.hits ?? []), ...pages.filter((page) => page.title.toLowerCase().includes(lowerQ))] : pages;
  const index = Math.min(active, Math.max(hits.length - 1, 0));
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [current, index]);
  const open = (item: PaletteHit | undefined) => {
    if (!item) return;
    navigate(item.go);
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown") { event.preventDefault(); setActive((index + 1) % Math.max(hits.length, 1)); }
    if (event.key === "ArrowUp") { event.preventDefault(); setActive((index - 1 + hits.length) % Math.max(hits.length, 1)); }
    if (event.key === "Enter") open(hits[index]);
  };

  return (
    <Modal onClose={onClose} title={msg.nav.search} width={600} top bare>
      <div className="pal-input"><Search size={17} aria-hidden />
      <input autoFocus type="search" aria-label={msg.nav.search} placeholder={msg.nav.searchPlaceholder} maxLength={300} value={query}
        onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onKey} /></div>
      <div ref={list} className="pal-list" role="listbox" aria-label={msg.nav.searchResults} aria-busy={loading}>
        {loading && <div className="empty" style={{ padding: 24 }}><p><Wait>{msg.nav.searching}</Wait></p></div>}
        {current?.state === "error" && <div className="empty" role="alert" style={{ padding: 24 }}><p>{current.message}</p></div>}
        {!loading && current?.state !== "error" && hits.length === 0 && <div className="empty" style={{ padding: 24 }}><p>{t(msg.nav.searchNotFound, { query: q })}</p></div>}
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
      <div className="pal-foot"><span><kbd>↑</kbd> <kbd>↓</kbd> {msg.nav.paletteSelectHint}</span><span><kbd>Enter</kbd> {msg.nav.paletteOpenHint}</span><span><kbd>Esc</kbd> {msg.nav.paletteCloseHint}</span><span style={{ marginLeft: "auto" }}>{msg.nav.paletteScopeHint}</span></div>
    </Modal>
  );
}
