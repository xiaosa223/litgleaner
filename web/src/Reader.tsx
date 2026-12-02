// 阅读页：顶栏 + 目录 | 正文（原版或段落视图）| 侧栏。正文优先：目录和侧栏可以折叠（第 12.8 节）。
import { useCallback, useEffect, useRef, useState } from "react";
import { parseChanged, parseNote, PARSE_POLL_LIMIT, PARSE_POLL_MS } from "./parsing";
import { api } from "./api";
import { FlowView, type FlowTranslation } from "./FlowView";
import { MetadataPrompt } from "./panel/Metadata";
import { Panel, PANEL_TABS, type Tab } from "./panel/Panel";
import { pageFromSearch, paperPageLink } from "./pageLink";
import { navigate, paths, updateQuery, useQueryField } from "./router";
import { selectForQa, type QaSelection } from "./qa";
import { AttachPdf } from "./AddPaper";
import { CanvasPickerModal, placeExcerptOnCanvas } from "./CanvasPickerModal";
import { usePdf } from "./pdf";
import { useI18n } from "./i18n";
import { MOD } from "./platform";
import { PdfView, type BlockAction, type Focus, type PdfZoom } from "./PdfView";
import { useMedia, usePref, useTranslateMode, type TranslateMode } from "./prefs";
import { ReaderHeader, type View } from "./ReaderHeader";
import { SelectionBar, NoteDialog, type NoteTarget } from "./SelectionBar";
import { readSelection, type TextSelection } from "./selection";
import { SelectionPopup } from "./SelectionPopup";
import { verifiedHighlights } from "./topicExport";
import { useTranslations } from "./translations";
import { useWholeTranslation, WholeTranslationDialog } from "./WholeTranslation";
import { Toc } from "./Toc";
import type { Annotation, BBox, Block, ReadingStatus } from "./types";
import { Modal, useToast } from "./ui";
import { useColumn } from "./useColumn";
import { useAsync } from "./useAsync";
import { useGuide } from "./useGuide";
import { currentPage, useReadingPosition } from "./useReadingPosition";
import { Wait } from "./Wait";

function locate(blocks: Block[], note: Annotation): Block | null {
  const same = (b: Block) => b.page === note.page && note.bbox !== null && b.bbox !== null && b.bbox.every((v, i) => v === note.bbox![i]);
  const quoted = (b: Block) => b.page === note.page && !!note.quote && b.text.replace(/\s+/g, " ").includes(note.quote);
  return blocks.find(same) ?? blocks.find(quoted) ?? null;
}

export function Reader({ paperId }: { paperId: string }) {
  const toast = useToast();
  const { ui, msg, t } = useI18n();
  const openStatusErrorRef = useRef(msg.reader.openStatusError);
  openStatusErrorRef.current = msg.reader.openStatusError;
  const [paperState, reload] = useAsync(() => api.paper(paperId), [paperId]);
  const paper = paperState.state === "ready" ? paperState.data : null;
  // 明确登记首次打开，不依赖翻页或滚动；失败保留提示，再次打开时可重试。
  useEffect(() => {
    let active = true;
    void api.openPaper(paperId).then(
      () => { if (active) reload(); },
      (error: unknown) => { if (active) toast(error instanceof Error ? error.message : openStatusErrorRef.current); },
    );
    return () => { active = false; };
  }, [paperId, reload, toast]);
  const [parseTimedOut, setParseTimedOut] = useState(false);
  useEffect(() => setParseTimedOut(false), [paperId]);
  const parsing = paper ? parseNote(paper, parseTimedOut, ui) : null;
  const waiting = !!parsing?.waiting;
  const shownPaper = useRef(paper);
  shownPaper.current = paper;
  // 段落结构识别完成前定时查状态，有变化才刷新阅读页，完成后原版视图上自动出现逐段按钮。
  // 单独请求、不经过 reload：某次查询失败只是跳过，下次再查，不会把整页换成错误提示。
  useEffect(() => {
    if (!waiting) return;
    let count = 0;
    let busy = false;
    let alive = true;
    const timer = window.setInterval(() => {
      if (++count > PARSE_POLL_LIMIT) { window.clearInterval(timer); setParseTimedOut(true); return; }
      if (busy) return;
      busy = true;
      api.paper(paperId).then(
        (latest) => { if (alive && shownPaper.current && parseChanged(shownPaper.current, latest)) reload(); },
        () => undefined,
      ).finally(() => { busy = false; });
    }, PARSE_POLL_MS);
    return () => { alive = false; window.clearInterval(timer); };
  }, [waiting, reload, paperId]);
  const [docState] = useAsync(() => (paper?.has_document ? api.document(paperId) : Promise.resolve(null)), [paperId, paper?.has_document, paper?.fulltext_status]);
  const doc = docState.state === "ready" ? docState.data : null;
  const { pdf, error: pdfError } = usePdf(paper?.has_pdf ? api.pdfUrl(paperId) : null);
  const [costState, reloadCosts] = useAsync(() => api.costs(paperId), [paperId]);
  const [preferred, setPreferred] = usePref<View>("view", "pdf");
  const [facets, setFacets] = usePref<boolean>("facets", false);
  const [tab, setTab] = useQueryField<Tab>("side", "guide", PANEL_TABS);
  const [scroller, setScroller] = useState<HTMLElement | null>(null);
  const [focus, setFocus] = useState<(Focus & { quote: string | null }) | null>(null);
  const [selection, setSelection] = useState<TextSelection | null>(null);
  const [noteTarget, setNoteTarget] = useState<NoteTarget | null>(null);
  const [canvasTarget, setCanvasTarget] = useState<NoteTarget | null>(null);
  const [autoHl, setAutoHl] = useState(false);
  const [help, setHelp] = useState(false);
  const [wholeOpen, setWholeOpen] = useState(false);
  const [pdfSearch, setPdfSearch] = useState({ open: false, nonce: 0 });
  const [exportingPdf, setExportingPdf] = useState(false);
  const [activeHeading, setActiveHeading] = useState<number | null>(null);
  const [zoom, setZoom] = useState<PdfZoom | null>(null);
  const [restored, setRestored] = useState(false);
  const [requestedPage, setRequestedPage] = useState(() => ({ page: pageFromSearch(window.location.search) }));
  const appliedPage = useRef<typeof requestedPage | null>(null);
  const [mode, setMode] = useTranslateMode();
  const lastMode = useRef<TranslateMode>(mode === "off" ? "parallel" : mode); // T 键在原文和上次的方式之间切换
  const canAsk = !!paper?.has_document;
  const [askQuote, setAskQuote] = useState<QaSelection | null>(null);
  const [open, setOpen] = useState(new Set<number>());
  const [hoverSentence, setHoverSentence] = useState<string | null>(null);
  const [popup, setPopup] = useState<TextSelection | null>(null);

  const blocks = doc?.blocks ?? [];
  const guide = useGuide(paperId);
  const translations = useTranslations(paperId, !!doc, reloadCosts);
  const canPdf = !!paper?.has_pdf && !pdfError, canFlow = !!doc;
  const view: View = preferred === "flow" && canFlow ? "flow" : canPdf ? "pdf" : canFlow ? "flow" : "pdf";
  const canTranslate = blocks.some((b) => b.translatable);
  const whole = useWholeTranslation(paperId, canTranslate, translations.reload);
  // 原版视图：并排需要版面位置和足够宽度，否则退回覆盖；段落视图没有版面，一律双栏对照
  const wide = useMedia("(min-width: 1100px)");
  const hasLayout = blocks.some((b) => b.translatable && b.bbox !== null);
  const pdfMode = view === "pdf" && canTranslate && mode !== "off";
  const showParallel = pdfMode && mode !== "overlay" && wide && hasLayout;
  const showOverlay = pdfMode && !showParallel && hasLayout;
  const showBilingual = canTranslate && mode !== "off" && !showOverlay && !showParallel;
  const shownMode: TranslateMode = showParallel ? "parallel" : showOverlay ? "overlay" : showBilingual ? "column" : "off";
  const chooseMode = (next: TranslateMode) => {
    if (next !== "off") lastMode.current = next;
    setMode(next);
  };
  const toggleOpen = (index: number) => {
    const next = new Set(open);
    if (next.has(index)) next.delete(index);
    else {
      next.add(index);
      if (!translations.done.has(index)) translations.translate(index);
    }
    setOpen(next);
  };
  const translation: FlowTranslation = {
    translations, bilingual: showBilingual, overlay: showOverlay, parallel: showParallel, open, onToggle: toggleOpen,
    pairing: { hover: hoverSentence, onHover: setHoverSentence },
  };
  const savePosition = useReadingPosition(paper, view, reload);
  const hasToc = blocks.some((b) => b.kind === "heading");
  // 目录在 1180 像素以上停靠在左侧，侧栏在 820 像素以上停靠在右侧；更窄时是浮层，默认收起
  const tocDocked = useMedia("(min-width: 1180px)");
  const toc = useColumn("toc", { docked: tocDocked, autoOpen: useMedia("(min-width: 1440px)"), yielding: showBilingual || showParallel });
  const panel = useColumn("assistant", { docked: useMedia("(min-width: 820px)"), autoOpen: useMedia("(min-width: 1024px)"), yielding: showBilingual || showParallel });
  const ask = (quote: string | null, page: number | null = null) => {
    try { setAskQuote(selectForQa(quote, page, ui)); }
    catch (cause) { toast(cause instanceof Error ? cause.message : msg.reader.selectionTooLongError); return; }
    updateQuery({ side: "qa", ask: null });
    panel.show();
  };

  const jumpTo = useCallback((block: Block | null, page: number, quote: string | null = null) => {
    if (view === "flow" && !block) block = blocks.find((b) => b.index >= (doc?.body_start ?? 0) && b.kind !== "reference" && b.page >= page) ?? null;
    setFocus({ block: block?.index ?? null, page, quote, nonce: Date.now() });
  }, [view, blocks, doc?.body_start]);

  const onPdfPage = useCallback((page: number) => {
    savePosition(page);
    let last: number | null = null;
    for (const block of blocks) {
      if (block.kind === "heading" && block.page <= page) last = block.index;
    }
    setActiveHeading(last);
  }, [blocks, savePosition]);

  const jumpToSection = useCallback((section: string) => {
    const clean = section.trim().toLowerCase();
    const match = blocks.find((b) => b.kind === "heading" && (b.text.toLowerCase().includes(clean) || clean.includes(b.text.trim().toLowerCase())));
    if (match) jumpTo(match, match.page);
    else toast(msg.reader.sectionNotFoundToast);
  }, [blocks, jumpTo, toast, msg.reader.sectionNotFoundToast]);

  useEffect(() => {
    const update = () => setRequestedPage({ page: pageFromSearch(window.location.search) });
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);

  // 检索结果可以跳回原文，同一篇论文内再次检索也能跳；不写阅读状态。
  useEffect(() => {
    if (requestedPage.page === null || appliedPage.current === requestedPage || !paper || !scroller || (view === "pdf" ? !pdf : !doc)) return;
    appliedPage.current = requestedPage;
    setRestored(true);
    const lastPage = pdf ? pdf.sizes.length - 1 : Math.max(0, ...blocks.map((block) => block.page));
    jumpTo(null, Math.min(requestedPage.page, Math.max(0, lastPage)));
  }, [requestedPage, paper, scroller, view, pdf, doc, blocks, jumpTo]);

  // 打开时回到上次读到的位置
  useEffect(() => {
    if (requestedPage.page !== null || restored || !paper || !scroller || (view === "pdf" ? !pdf : !doc)) return;
    setRestored(true);
    const page = paper.reading?.position?.page;
    if (typeof page === "number" && page > 0) jumpTo(null, page);
  }, [requestedPage, restored, paper, scroller, view, pdf, doc, jumpTo]);

  const create = async (kind: "highlight" | "note", target: NoteTarget, body: string | null) => {
    try {
      await api.addAnnotation(paperId, {
        kind, body, quote: target.quote, page: target.page, bbox: target.block?.bbox ?? null, rects: kind === "highlight" ? target.rects : [],
      });
      toast(kind === "highlight" ? msg.reader.highlightedToast : msg.reader.notedToast);
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.saveRetry);
    }
  };

  const selectionBBox = (target: NoteTarget): BBox | undefined => {
    if (target.block?.bbox) return target.block.bbox;
    if (!target.rects.length) return undefined;
    const x0 = Math.max(0, Math.min(...target.rects.map((r) => r[0])));
    const y0 = Math.max(0, Math.min(...target.rects.map((r) => r[1])));
    const x1 = Math.min(1000, Math.max(...target.rects.map((r) => r[0] + r[2])));
    const y1 = Math.min(1000, Math.max(...target.rects.map((r) => r[1] + r[3])));
    return x1 > x0 && y1 > y0 ? [x0, y0, x1, y1] : undefined;
  };

  const onSelectionAction = (action: "translate" | "highlight" | "note" | "canvas" | "ask" | "auto", sel: TextSelection) => {
    setSelection(null);
    if (action === "translate") { setPopup(sel); return; }
    const target: NoteTarget = { quote: sel.text, page: sel.page, block: sel.block, rects: sel.rects };
    if (action === "ask") { sel.clear(); ask(sel.text, sel.page); return; }
    if (action === "note") { setNoteTarget(target); return; }
    if (action === "canvas") { sel.clear(); setCanvasTarget(target); return; }
    if (action === "auto") { setAutoHl(true); toast(msg.reader.autoHighlightOnToast); }
    sel.clear();
    void create("highlight", target, null);
  };

  const onBlockAction = (action: BlockAction, block: Block) => {
    if (action === "ask") { ask(block.text, block.page); return; }
    setNoteTarget({ quote: null, page: block.page, block, rects: [] });
  };

  const onSelected = (sel: TextSelection | null) => {
    setPopup(null);
    if (!sel) return setSelection(null);
    if (autoHl) { sel.clear(); return void create("highlight", { quote: sel.text, page: sel.page, block: sel.block, rects: sel.rects }, null); }
    setSelection(sel);
  };

  // 段落视图读浏览器选区；原版视图的选区由 PDF 引擎回调 onSelected
  const onMouseUp = (event: React.MouseEvent) => {
    if (view !== "flow" || !scroller || (event.target as HTMLElement).closest(".acts, .side, button")) return;
    window.setTimeout(() => onSelected(readSelection(scroller, blocks)), 0);
  };

  const onScroll = () => {
    setSelection(null);
    if (!scroller || view !== "flow") return; // 原版视图自己滚动，页码由 PdfView 回调
    const page = currentPage(scroller, "[data-page]", "page");
    if (page !== null) savePosition(page);
    const headings = [...scroller.querySelectorAll<HTMLElement>(".flow .hd")].filter((h) => h.getBoundingClientRect().top < 160);
    const last = headings.pop();
    setActiveHeading(last ? Number(last.id.slice(2)) : null);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "f" && view === "pdf" && pdf) {
        event.preventDefault();
        setPdfSearch((current) => ({ open: true, nonce: current.nonce + 1 }));
        return;
      }
      // 输入框里打字、按着修饰键（如搜索的快捷键）、或有弹窗和菜单时，不触发阅读页的快捷键；它们自己处理 Esc
      if ((event.target as HTMLElement).matches("textarea, input, select")) return;
      if (event.metaKey || event.ctrlKey || event.altKey || document.querySelector(".modal, .menu")) return;
      if (event.key === "1" && canPdf) setPreferred("pdf");
      if (event.key === "2" && canFlow) setPreferred("flow");
      if (view === "pdf" && zoom) {
        if (event.key === "+" || event.key === "=") { event.preventDefault(); zoom.zoomIn(); return; }
        if (event.key === "-") { event.preventDefault(); zoom.zoomOut(); return; }
        if (event.key === "0") { event.preventDefault(); zoom.fitWidth(); return; }
      }
      if (event.key === "/" && canAsk) { event.preventDefault(); ask(null); }
      if ((event.key === "t" || event.key === "T") && canTranslate) chooseMode(mode === "off" ? lastMode.current : "off");
      if (event.key === "[" && hasToc) toc.toggle();
      if (event.key === "]") panel.toggle();
      if (event.key === "?") setHelp(true);
      if (event.key === "Escape") {
        if (pdfSearch.open) { setPdfSearch((current) => ({ ...current, open: false })); return; }
        if (selection || popup) { setSelection(null); setPopup(null); return; }
        if (autoHl) { setAutoHl(false); toast(msg.reader.autoHighlightOffToast); return; }
        pure();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (paperState.state === "loading") return <div className="view-msg"><Wait>{msg.common.loading}</Wait></div>;
  if (paperState.state === "error") return <div className="view-msg">{paperState.message}</div>;
  const data = paperState.data;
  const facetItems = verifiedHighlights(data.extraction);
  function pure() {
    chooseMode("off");
    setFacets(false);
    setOpen(new Set());
    toast(msg.reader.backToSourceToast);
  }
  const changeStatus = (next: ReadingStatus) => void api.setReading(paperId, next, data.reading?.position ?? undefined).then(
    () => { toast(t(msg.paperCard.markedAsToast, { status: msg.panel.guideTab.readingStatuses[next] })); reload(); },
    (e: Error) => toast(e.message),
  );
  const reparse = async () => {
    try {
      const res = await api.reparsePaper(paperId);
      setParseTimedOut(false);
      toast(res.already_queued ? msg.reader.reparseAlreadyQueuedToast : msg.reader.reparseQueuedToast);
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.reader.reparseFailedToast);
    }
  };
  const keys: [string, string][] = [
    [msg.reader.shortcutSelect, msg.reader.shortcutSelectDesc],
    ["T", msg.reader.shortcutToggleTranslate],
    ["1 / 2", msg.reader.shortcutViewSwitch],
    ["+ / - / 0", msg.reader.shortcutZoom],
    ["[ / ]", msg.reader.shortcutPanels],
    [`${MOD} F`, msg.reader.shortcutFind],
    [`${MOD} K`, msg.reader.shortcutSearch],
    ["Esc", msg.reader.shortcutEsc],
    ["?", msg.reader.shortcutHelp],
    ...(canAsk ? [["/", msg.reader.shortcutAsk] as [string, string]] : []),
  ];

  const exportPdf = async (exportMode: "translated" | "bilingual") => {
    if (exportingPdf) return;
    setExportingPdf(true);
    toast(msg.reader.exportPdfBusy);
    try {
      const blob = await api.downloadTranslatedPdf(paperId, exportMode);
      const url = URL.createObjectURL(blob);
      const cleanName = data.title.slice(0, 60).replace(/[/\\?%*:|"<>]/g, "_").trim() || "paper";
      const link = Object.assign(document.createElement("a"), { href: url, download: `${cleanName}-${exportMode}.pdf` });
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(msg.reader.exportPdfDone);
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.unknownError);
    } finally {
      setExportingPdf(false);
    }
  };

  return (
    <div className="app">
      <ReaderHeader paper={data} view={view} canPdf={canPdf} canFlow={canFlow}
        costs={costState.state === "ready" ? costState.data : null}
        mode={shownMode} canTranslate={canTranslate} canParallel={hasLayout} narrow={!wide} onMode={chooseMode}
        toc={{ available: hasToc, open: toc.open, toggle: toc.toggle }} panel={panel}
        facets={{ available: facetItems.length > 0, on: facets, toggle: () => setFacets(!facets) }}
        onView={setPreferred} onStatus={changeStatus} onPure={pure} onHelp={() => setHelp(true)}
        onTranslateAll={() => { setWholeOpen(true); void whole.refresh(); }}
        onExportPdf={data.has_pdf && canTranslate ? (m) => void exportPdf(m) : null}
        onSearchPdf={view === "pdf" && pdf ? () => setPdfSearch((current) => ({ open: true, nonce: current.nonce + 1 })) : null}
        onReparse={data.has_pdf ? () => void reparse() : null}
        progress={whole.running && whole.plan ? t(msg.reader.wholeProgressTag, { n: whole.plan.pending }) : null}
        zoom={view === "pdf" ? zoom : null} />
      <div className={`layout${hasToc && toc.open ? " has-toc" : ""}${panel.open ? " has-panel" : ""}`}>
        {hasToc && toc.open && (
          // 目录是浮层时，跳转后收起，不挡正文
          <Toc blocks={blocks} active={activeHeading} onJump={(b) => { jumpTo(b, b.page); if (!tocDocked) toc.toggle(); }} />
        )}
        <main className={`doc${view === "pdf" && pdf ? " pdf-mode" : ""}`} ref={setScroller} onScroll={onScroll} onMouseUp={onMouseUp}>
          {!panel.open && <MetadataPrompt paper={data} onSaved={reload} onlyWhenPending />}
          {!data.has_pdf && (data.has_document
            ? <div className="degraded"><AttachPdf paper={{ id: paperId, title: data.title }} onAdded={reload} /></div>
            : <article className="flow"><h1>{data.title}</h1><div className="degraded">{msg.reader.noFulltextYet} <AttachPdf paper={{ id: paperId, title: data.title }} onAdded={reload} /></div><p>{data.abstract ?? msg.reader.noAbstract}</p></article>
          )}
          {parsing && (
            <div className="degraded parse-note" role="status">
              {parsing.text}
              {!parsing.waiting && data.has_pdf && (
                <> <button type="button" className="linkbtn" onClick={() => void reparse()}>{msg.reader.reparseLink}</button></>
              )}
            </div>
          )}
          {view === "pdf" && pdfError && <div className="view-msg">{pdfError}</div>}
          {view === "pdf" && canPdf && !pdf && <div className="view-msg"><Wait>{msg.reader.openingPdf}</Wait></div>}
          {view === "pdf" && pdf && <PdfView pdf={pdf} blocks={blocks} annotations={data.annotations} facets={facets ? facetItems : []}
            focus={focus} onAction={onBlockAction} translation={translation} onPage={onPdfPage} onSelect={onSelected} canAsk={canAsk} onZoom={setZoom}
            search={{ open: pdfSearch.open, nonce: pdfSearch.nonce, onClose: () => setPdfSearch((current) => ({ ...current, open: false })) }} />}
          {view === "flow" && doc && <FlowView paper={data} document={doc} pdf={pdf} annotations={data.annotations} facets={facets ? facetItems : []}
            guide={guide.page?.view.guide ?? null}
            focus={focus} scroller={scroller} onAction={onBlockAction} onToPdf={(b) => { setPreferred("pdf"); window.setTimeout(() => jumpTo(b, b.page), 60); }}
            onJumpPage={(page, quote) => jumpTo(null, page, quote)} onOpenCard={() => { setTab("card"); panel.show(); }}
            translation={translation} canAsk={canAsk} />}
        </main>
        <Panel open={panel.open} tab={tab} onTab={setTab} paper={data} guide={guide} canAsk={canAsk} askQuote={askQuote} onAskQuote={setAskQuote}
          onChange={reload} onStatus={changeStatus} onAnswered={reloadCosts} onJumpSection={jumpToSection}
          onJumpCitation={(citation) => citation.paper_id === paperId ? jumpTo(null, citation.page, citation.quote) : navigate(paperPageLink(citation.paper_id, citation.page))}
          onJumpNote={(note) => note.page !== null && jumpTo(locate(blocks, note), note.page, note.quote)} />
      </div>
      {selection && <SelectionBar selection={selection} autoHl={autoHl} canAsk={canAsk} onAction={(a) => onSelectionAction(a, selection)} />}
      {popup && <SelectionPopup selection={popup} translations={translations} onClose={() => setPopup(null)}
        onOpenBlock={(index) => { setPopup(null); if (!open.has(index)) toggleOpen(index); }}
        onAsk={canAsk ? () => { const p = popup; setPopup(null); ask(p.text, p.page); } : null}
        onNote={() => { const p = popup; setPopup(null); setNoteTarget({ quote: p.text, page: p.page, block: p.block, rects: p.rects }); }} />}
      {noteTarget && <NoteDialog target={noteTarget} onCancel={() => setNoteTarget(null)}
        onSave={(body) => { const t = noteTarget; setNoteTarget(null); window.getSelection()?.removeAllRanges(); void create("note", t, body); }} />}
      {canvasTarget && canvasTarget.quote && (
        <CanvasPickerModal title={msg.reader.clipToCanvasTitle} preferredTopicId={null} preview={canvasTarget.quote}
          onClose={() => setCanvasTarget(null)}
          onSelect={async (canvas) => {
            const t = canvasTarget;
            await placeExcerptOnCanvas(canvas.id, {
              paperId,
              quote: t.quote ?? "",
              page: t.page,
              bbox: selectionBBox(t),
            });
            setCanvasTarget(null);
            window.getSelection()?.removeAllRanges();
            toast(msg.reader.clippedToCanvasToast, { label: msg.reader.openCanvasAction, onClick: () => navigate(paths.canvas(canvas.id)) });
          }} />
      )}
      {wholeOpen && <WholeTranslationDialog plan={whole.plan} failure={whole.failure} onConfirm={whole.confirm} onRefresh={whole.refresh} onClose={() => setWholeOpen(false)} />}
      {help && (
        <Modal onClose={() => setHelp(false)} width={440}>
          <h3 className="dialog-title">{msg.reader.shortcutsTitle}</h3>
          <table className="keys"><tbody>
            {keys.map(([key, what]) => <tr key={key}><td><kbd>{key}</kbd></td><td>{what}</td></tr>)}
          </tbody></table>
        </Modal>
      )}
    </div>
  );
}
