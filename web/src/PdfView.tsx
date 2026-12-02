// 原版视图：EmbedPDF（PDFium wasm）负责滚动、虚拟化、渲染和按字形选字（ADR 0006）；
// 每页的段落区域、高亮和译文栏见 PdfPage。插件配置参照 Agentero 的 pdf-viewer.tsx（MIT，见 THIRD_PARTY.md）。
import { createPluginRegistration } from "@embedpdf/core";
import { EmbedPDF, useDocumentState } from "@embedpdf/core/react";
import { DocumentContent, DocumentManagerPluginPackage } from "@embedpdf/plugin-document-manager/react";
import { GlobalPointerProvider, InteractionManagerPluginPackage } from "@embedpdf/plugin-interaction-manager/react";
import { RenderPluginPackage } from "@embedpdf/plugin-render/react";
import { ScrollPluginPackage, Scroller, useScroll, useScrollCapability } from "@embedpdf/plugin-scroll/react";
import { SearchPluginPackage, useSearch } from "@embedpdf/plugin-search/react";
import { SelectionPluginPackage, useSelectionCapability } from "@embedpdf/plugin-selection/react";
import { TilingPluginPackage } from "@embedpdf/plugin-tiling/react";
import { Viewport, ViewportPluginPackage } from "@embedpdf/plugin-viewport/react";
import { ZoomMode, ZoomPluginPackage, useZoom } from "@embedpdf/plugin-zoom/react";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type MouseEvent, type MutableRefObject } from "react";
import type { FlowTranslation } from "./FlowView";
import { useI18n } from "./i18n";
import type { PdfState } from "./pdf";
import { COLUMN_GAP, DOC_ID, PdfPage, hitBlock, type BlockAction, type Focus, type PagePairing } from "./PdfPage";
import { nextBlock } from "./blockNav";
import { pdfSelection, type TextSelection } from "./selection";
import type { FacetHighlight } from "./topicExport";
import type { Annotation, Block } from "./types";
import { Wait } from "./Wait";

export { hitBlock, isBody, type BlockAction, type Focus } from "./PdfPage";

const MAX_PAGE_WIDTH = 900;
const ACTS_GUTTER = 70; // 段落右侧“译 / 问 / 记”按钮的位置
const VIEWPORT_GAP = 10;
const GUTTER_STEP = 16;
const RESIZE_SETTLE_MS = 300;

export interface PdfZoom {
  percent: number;
  zoomIn: () => void;
  zoomOut: () => void;
  fitWidth: () => void;
}

export interface PdfSearchControl {
  open: boolean;
  nonce: number;
  onClose: () => void;
}

interface ViewProps {
  pdf: PdfState; blocks: Block[]; annotations: Annotation[]; facets?: FacetHighlight[]; focus: Focus | null;
  onAction: (action: BlockAction, block: Block) => void; translation: FlowTranslation;
  onPage: (page: number) => void; onSelect: (selection: TextSelection | null) => void; canAsk: boolean;
  onZoom?: (zoom: PdfZoom | null) => void;
  search?: PdfSearchControl;
}

type PagesProps = ViewProps & {
  page: MutableRefObject<number>; gutter: number; hovered: number | null; onHover: (i: number | null) => void;
};

function useBlockSelection(blocks: Block[], go: (block: Block) => void, enabled: boolean) {
  const [selected, setSelected] = useState<number | null>(null);
  const latest = useRef({ blocks, go, selected });
  latest.current = { blocks, go, selected };
  useEffect(() => { if (!enabled) setSelected(null); }, [enabled]);
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      const { blocks: b, go: jump, selected: current } = latest.current;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (current === null || target?.isContentEditable || target?.closest("textarea, input, select, [role=menu], [role=tablist], [role=dialog], .modal, .menu")) return;
      if (document.querySelector(".modal, .menu")) return;
      if (event.key === "Escape") { event.stopPropagation(); setSelected(null); return; }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      event.stopPropagation();
      const next = nextBlock(b, current, event.key === "ArrowDown" ? 1 : -1);
      if (next) { setSelected(next.index); jump(next); }
    };
    const onDown = (event: globalThis.MouseEvent) => {
      if (!(event.target as HTMLElement).closest(".ppage .tl, .tl-bar")) setSelected(null);
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("mousedown", onDown);
    };
  }, [enabled]);
  return [selected, setSelected] as const;
}

function PdfSearchBar({ open, nonce, onClose, onNavigate }: PdfSearchControl & {
  onNavigate: (pageIndex: number, yPt?: number) => void;
}) {
  const { msg } = useI18n();
  const { state, provides } = useSearch(DOC_ID);
  const scopeRef = useRef(provides);
  scopeRef.current = provides;
  const navRef = useRef(onNavigate);
  navRef.current = onNavigate;
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const lastNav = useRef<string>("");

  useEffect(() => {
    const scope = scopeRef.current;
    if (!scope) return;
    if (open) {
      scope.startSearch();
      inputRef.current?.focus();
      inputRef.current?.select();
    } else {
      scope.stopSearch();
    }
  }, [open, nonce, Boolean(provides)]);

  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (!trimmed) {
      scopeRef.current?.stopSearch();
      scopeRef.current?.startSearch();
      return;
    }
    const timer = window.setTimeout(() => {
      scopeRef.current?.searchAllPages(trimmed);
    }, 180);
    return () => window.clearTimeout(timer);
  }, [open, query]);

  useEffect(() => {
    if (!open || !state?.results?.length) return;
    const active = state.results[state.activeResultIndex];
    if (!active) return;
    const key = `${state.query}:${state.activeResultIndex}:${active.pageIndex}`;
    if (key === lastNav.current) return;
    lastNav.current = key;
    navRef.current(active.pageIndex, active.rects[0]?.origin.y);
  }, [open, state?.activeResultIndex, state?.results, state?.query]);

  if (!open) return null;
  const total = state?.total ?? 0;
  const activeIdx = state?.activeResultIndex ?? 0;
  const countText = state?.loading ? "…" : total > 0 ? `${activeIdx + 1} / ${total}` : query.trim() ? "0 / 0" : "";

  const submit = (reverse: boolean) => {
    const trimmed = query.trim();
    if (!trimmed || !scopeRef.current) return;
    if (state?.query !== trimmed) {
      scopeRef.current.searchAllPages(trimmed);
      return;
    }
    if (reverse) scopeRef.current.previousResult();
    else scopeRef.current.nextResult();
  };

  return (
    <div className="pdf-findbar" role="search" aria-label={msg.reader.findPlaceholder}>
      <input
        ref={inputRef}
        type="search"
        value={query}
        placeholder={msg.reader.findPlaceholder}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") { e.preventDefault(); onClose(); }
          else if (e.key === "Enter") { e.preventDefault(); submit(e.shiftKey); }
        }}
      />
      <span className="count" aria-live="polite">{countText}</span>
      <button type="button" className="iconx" disabled={total === 0} title={msg.reader.findPrev} aria-label={msg.reader.findPrev} onClick={() => scopeRef.current?.previousResult()}>
        <ChevronUp size={15} aria-hidden />
      </button>
      <button type="button" className="iconx" disabled={total === 0} title={msg.reader.findNext} aria-label={msg.reader.findNext} onClick={() => scopeRef.current?.nextResult()}>
        <ChevronDown size={15} aria-hidden />
      </button>
      <button type="button" className="iconx" title={msg.reader.findClose} aria-label={msg.reader.findClose} onClick={onClose}>
        <X size={15} aria-hidden />
      </button>
    </div>
  );
}

function Pages({ blocks, annotations, facets, focus, onAction, translation, onPage, onSelect, page, gutter, hovered, onHover, canAsk, onZoom, search }: PagesProps) {
  // useScroll 每次渲染都返回新的 scope 对象，不能放进 effect 依赖（否则每次重渲染都会重新跳页，
  // 拖选会被打断）。和 Agentero 一样用 ref 持有，effect 只依赖“是否就绪”。
  const { provides: scroll } = useScroll(DOC_ID);
  const { provides: scrollCapability } = useScrollCapability();
  const { state: zoomState, provides: zoomScope } = useZoom(DOC_ID);
  const zoomRef = useRef(zoomScope);
  zoomRef.current = zoomScope;
  const scrollRef = useRef(scroll);
  scrollRef.current = scroll;
  const [layoutReady, setLayoutReady] = useState(false);
  const ready = Boolean(scroll) && layoutReady;
  const { provides: selectionCap } = useSelectionCapability();
  const pages = useDocumentState(DOC_ID)?.document?.pages;
  const sizes = useMemo(() => pages?.map((p) => p.size) ?? [], [pages]);
  const latest = useRef({ sizes, blocks, onSelect, onPage });
  latest.current = { sizes, blocks, onSelect, onPage };
  const [focused, setFocused] = useState<number | null>(null);
  const percent = Math.round((zoomState?.currentZoomLevel ?? 1) * 100);

  useEffect(() => {
    if (!onZoom) return;
    if (!zoomRef.current) { onZoom(null); return; }
    onZoom({
      percent,
      zoomIn: () => zoomRef.current?.zoomIn(),
      zoomOut: () => zoomRef.current?.zoomOut(),
      fitWidth: () => zoomRef.current?.requestZoom(ZoomMode.FitWidth),
    });
    return () => onZoom(null);
  }, [onZoom, percent, Boolean(zoomScope)]);

  // 能拿到 capability 时 Scroller 的 DOM 还可能未布局。此时 scrollToPage 会被
  // 浏览器截为 0；等插件的可回放 layout-ready 事件再恢复位置或执行搜索跳转。
  useEffect(() => {
    if (!scrollCapability) return;
    return scrollCapability.onLayoutReady((event) => {
      if (event.documentId === DOC_ID) setLayoutReady(true);
    });
  }, [scrollCapability]);

  useEffect(() => {
    const current = scrollRef.current;
    if (!current || !ready) return;
    if (page.current > 0) current.scrollToPage({ pageNumber: page.current + 1, behavior: "instant" });
    return current.onPageChange((event) => {
      page.current = event.pageNumber - 1;
      latest.current.onPage(page.current);
    });
  }, [ready, page]);

  useEffect(() => {
    if (!selectionCap) return;
    const scope = selectionCap.forDocument(DOC_ID);
    let latestRun = 0;
    const offEnd = scope.onEndSelection(() => {
      const run = (latestRun += 1); // 取文字是异步的：连续选两次时只认最后一次
      const { sizes: s, blocks: b } = latest.current;
      void pdfSelection(scope, s, b).then((sel) => run === latestRun && latest.current.onSelect(sel));
    });
    return () => {
      latestRun += 1; // 卸载后晚到的结果也丢掉
      offEnd();
    };
  }, [selectionCap]);

  useEffect(() => {
    const current = scrollRef.current;
    if (!focus || !current || !ready) return;
    const { blocks: b, sizes: s } = latest.current;
    const block = b.find((x) => x.index === focus.block);
    const y = block?.bbox ? (block.bbox[1] / 1000) * (s[focus.page]?.height ?? 0) : 0;
    current.scrollToPage({ pageNumber: focus.page + 1, pageCoordinates: { x: 0, y: Math.max(0, y - 40) }, behavior: "smooth" });
    setFocused(focus.block);
    const timer = window.setTimeout(() => setFocused(null), 1800);
    return () => window.clearTimeout(timer);
  }, [focus, ready]);

  const scrollToBlock = (block: Block) => {
    const height = latest.current.sizes[block.page]?.height ?? 0;
    const y = block.bbox ? (block.bbox[1] / 1000) * height : 0;
    scrollRef.current?.scrollToPage({ pageNumber: block.page + 1, pageCoordinates: { x: 0, y: Math.max(0, y - 80) }, behavior: "smooth" });
  };
  const scrollToMatch = (pageIndex: number, yPt?: number) => {
    if (!ready || !scrollRef.current) return;
    scrollRef.current.scrollToPage({
      pageNumber: pageIndex + 1,
      pageCoordinates: yPt !== undefined ? { x: 0, y: Math.max(0, yPt - 40) } : undefined,
      behavior: "smooth",
    });
  };
  const [selected, setSelected] = useBlockSelection(blocks, scrollToBlock, translation.parallel);
  const pairing: PagePairing = { hovered, selected, onHover, onSelect: setSelected };
  return (
    <>
      {search && <PdfSearchBar open={search.open} nonce={search.nonce} onClose={search.onClose} onNavigate={scrollToMatch} />}
      <Viewport documentId={DOC_ID} className="pdf-viewport">
      {/* 拖选时指针移出页面也不中断 */}
      {/* 缩放按右侧留白算页宽，但滚动内容仍在整个视口里居中；左移半个留白，译文栏和按钮才放得下 */}
      <GlobalPointerProvider documentId={DOC_ID} style={{ position: "relative", left: -gutter / 2 }}>
        <Scroller documentId={DOC_ID} renderPage={(layout) => (
          <PdfPage index={layout.pageIndex} width={layout.width} height={layout.height} blocks={blocks} annotations={annotations}
            facets={facets} hovered={hovered} focused={focused} onAction={onAction} tr={translation} pairing={pairing} canAsk={canAsk} />
        )} />
      </GlobalPointerProvider>
    </Viewport>
    </>
  );
}

function useGutter(parallel: boolean): [number, (element: HTMLDivElement | null) => void] {
  const [width, setWidth] = useState(0);
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!parallel || !host) return;
    let timer: number | undefined;
    const observer = new ResizeObserver(([entry]) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setWidth(entry.contentRect.width), RESIZE_SETTLE_MS);
    });
    observer.observe(host);
    setWidth(host.clientWidth);
    return () => { window.clearTimeout(timer); observer.disconnect(); };
  }, [parallel, host]);
  if (!parallel || width === 0) return [ACTS_GUTTER, setHost];
  const pairedPageGutter = (width + COLUMN_GAP) / 2 - VIEWPORT_GAP;
  return [Math.ceil(pairedPageGutter / GUTTER_STEP) * GUTTER_STEP, setHost];
}

export function PdfView(props: ViewProps) {
  const { msg } = useI18n();
  const { pdf, blocks, translation } = props;
  const page = useRef(0); // 切换并排会重建查看器，用它回到原来的页
  const [hovered, setHovered] = useState<number | null>(null);
  const [gutter, hostRef] = useGutter(translation.parallel);
  const plugins = useMemo(() => [
    createPluginRegistration(DocumentManagerPluginPackage, {
      initialDocuments: [{ buffer: pdf.bytes.slice(0), documentId: DOC_ID, name: DOC_ID }],
    }),
    createPluginRegistration(ViewportPluginPackage, { viewportGap: VIEWPORT_GAP }),
    createPluginRegistration(ScrollPluginPackage, { defaultBufferSize: 2 }),
    createPluginRegistration(RenderPluginPackage),
    createPluginRegistration(TilingPluginPackage, { tileSize: 512 }),
    createPluginRegistration(ZoomPluginPackage, { defaultZoomLevel: ZoomMode.FitWidth, viewportPaddingRight: gutter }),
    createPluginRegistration(InteractionManagerPluginPackage),
    createPluginRegistration(SearchPluginPackage),
    // 只选文字：框选容易在字形边缘误触，画出大块蓝框
    createPluginRegistration(SelectionPluginPackage, { marquee: { enabled: false } }),
  ], [pdf.bytes, gutter]);

  const onMove = (event: MouseEvent) => {
    const element = (event.target as HTMLElement).closest<HTMLElement>(".page");
    if (element?.classList.contains("ppage")) return;
    if (!element) return setHovered(null);
    const r = element.getBoundingClientRect();
    const hit = hitBlock(blocks, Number(element.dataset.p), ((event.clientX - r.left) / r.width) * 1000, ((event.clientY - r.top) / r.height) * 1000);
    setHovered(hit?.index ?? null);
  };

  return (
    <div className="pdf-host" ref={hostRef} style={{ maxWidth: translation.parallel ? MAX_PAGE_WIDTH * 2 + COLUMN_GAP : MAX_PAGE_WIDTH + gutter }}
      onMouseMove={onMove} onMouseLeave={() => setHovered(null)}>
      <EmbedPDF key={gutter} engine={pdf.engine} plugins={plugins}>
        {({ activeDocumentId }) => activeDocumentId && (
          <DocumentContent documentId={activeDocumentId}>
            {({ isLoaded, isError }) => isError ? <div className="view-msg">{msg.reader.pdfOpenFailed}</div>
              : isLoaded ? <Pages {...props} page={page} gutter={gutter} hovered={hovered} onHover={setHovered} /> : <div className="view-msg"><Wait>{msg.reader.openingPdf}</Wait></div>}
          </DocumentContent>
        )}
      </EmbedPDF>
    </div>
  );
}
