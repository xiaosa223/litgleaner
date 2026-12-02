// 阅读页顶栏：只放返回、目录、标题、原文与译文的切换、“显示”面板、侧栏和帮助（第 12.8 节）。
import { ArrowLeft, Keyboard, PanelLeft, PanelRight, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { MOD } from "./platform";
import { fulltextLabel } from "./parsing";
import { PublicationDetails, publicationByline } from "./PublicationDetails";
import { publicationBadges } from "./publication";
import type { PdfZoom } from "./PdfView";
import type { TranslateMode } from "./prefs";
import { goBack, paths } from "./router";
import { useI18n } from "./i18n";
import type { PaperView, ReadingStatus } from "./types";
import { useIndicator } from "./useMotion";
import { Wait } from "./Wait";

export type View = "pdf" | "flow";
export interface Costs { month_usd: number; paper_usd: number | null }

const STATUS_KEYS: ReadingStatus[] = ["queued", "reading", "read", "abandoned"];

function DisplayMenuContent(props: {
  view: View; canPdf: boolean; canFlow: boolean; costs: Costs | null; note: string | null;
  status: ReadingStatus | null; zoom: PdfZoom | null; facets: { available: boolean; on: boolean; toggle: () => void };
  onStatus: (status: ReadingStatus) => void; onView: (view: View) => void;
  onPure: () => void; onTranslateAll: (() => void) | null; onExportPdf?: ((mode: "translated" | "bilingual") => void) | null;
  onReparse?: (() => void) | null; onClose: () => void;
}) {
  const { view, canPdf, canFlow, costs, note, status, zoom, facets, onStatus, onView, onPure, onTranslateAll, onExportPdf, onReparse, onClose } = props;
  const { msg, t } = useI18n();
  const viewRef = useIndicator<HTMLDivElement>();
  return (
    <div className="menu" role="group" aria-label={msg.reader.displaySettingsAria}>
      <div className="menu-row">
        <span>{msg.reader.viewLabel}</span>
        <div className="seg" ref={viewRef}>
          <button aria-pressed={view === "pdf"} disabled={!canPdf} title={msg.reader.viewPdfTitle} onClick={() => onView("pdf")}>{msg.reader.pdfView}</button>
          <button aria-pressed={view === "flow"} disabled={!canFlow} title={msg.reader.viewFlowTitle} onClick={() => onView("flow")}>{msg.reader.flowView}</button>
        </div>
      </div>
      <div className="menu-row">
        <span>{msg.reader.readingStatusLabel}</span>
        <select className="pick" aria-label={msg.reader.readingStatusLabel} value={status ?? "reading"} onChange={(e) => onStatus(e.target.value as ReadingStatus)}>
          {STATUS_KEYS.map((key) => <option key={key} value={key}>{msg.panel.guideTab.readingStatuses[key]}</option>)}
        </select>
      </div>
      {facets.available && (
        <div className="menu-row">
          <span>{msg.reader.facetHighlightLabel}</span>
          <button className="ghost sm" aria-pressed={facets.on} onClick={facets.toggle}>{facets.on ? msg.reader.facetOn : msg.reader.facetEnable}</button>
        </div>
      )}
      {view === "pdf" && zoom && (
        <div className="menu-row">
          <span>{msg.reader.zoomLabel}</span>
          <div className="seg" role="group" aria-label={msg.reader.zoomAria}>
            <button title={msg.reader.zoomOutTitle} onClick={zoom.zoomOut}>−</button>
            <button title={msg.reader.zoomFitTitle} onClick={zoom.fitWidth}>{zoom.percent}%</button>
            <button title={msg.reader.zoomInTitle} onClick={zoom.zoomIn}>+</button>
          </div>
        </div>
      )}
      {note && <div className="menu-note">{note}</div>}
      {onTranslateAll && <button className="menu-item" onClick={() => { onTranslateAll(); onClose(); }}>{msg.reader.translateAllBtn}</button>}
      {onExportPdf && (
        <>
          <button className="menu-item" onClick={() => { onExportPdf("translated"); onClose(); }}>{msg.reader.exportTranslatedPdf}</button>
          <button className="menu-item" onClick={() => { onExportPdf("bilingual"); onClose(); }}>{msg.reader.exportBilingualPdf}</button>
        </>
      )}
      {onReparse && <button className="menu-item" onClick={() => { onReparse(); onClose(); }}>{msg.reader.reparse}</button>}
      <button className="menu-item" onClick={() => { onPure(); onClose(); }}>{msg.reader.pureBtn}<kbd>Esc</kbd></button>
      {costs && (
        <div className="menu-foot" title={msg.reader.costsTitle}>
          {msg.reader.costsFootPrefix}
          {costs.paper_usd !== null && t(msg.reader.costsFootPaper, { amount: costs.paper_usd.toFixed(3) })}
          {t(msg.reader.costsFootMonth, { amount: costs.month_usd.toFixed(2) })}
        </div>
      )}
    </div>
  );
}

function DisplayMenu(props: Omit<Parameters<typeof DisplayMenuContent>[0], "onClose">) {
  const { msg } = useI18n();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => !root.current?.contains(event.target as Node) && setOpen(false);
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div className="menu-root" ref={root}>
      <button className="ghost iconbtn" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} title={msg.reader.displayBtnTitle}>
        <SlidersHorizontal size={15} aria-hidden /><span className="btn-lbl">{msg.reader.displayBtnLabel}</span>
      </button>
      {open && <DisplayMenuContent {...props} onClose={() => setOpen(false)} />}
    </div>
  );
}

export function ReaderHeader(props: {
  paper: PaperView; view: View; canPdf: boolean; canFlow: boolean; costs: Costs | null;
  mode: TranslateMode; canTranslate: boolean; canParallel: boolean; narrow: boolean; onMode: (mode: TranslateMode) => void;
  toc: { available: boolean; open: boolean; toggle: () => void }; panel: { open: boolean; toggle: () => void };
  facets: { available: boolean; on: boolean; toggle: () => void };
  onView: (view: View) => void; onStatus: (status: ReadingStatus) => void; onPure: () => void; onHelp: () => void;
  onTranslateAll: () => void; onExportPdf?: ((mode: "translated" | "bilingual") => void) | null;
  onSearchPdf?: (() => void) | null; onReparse?: (() => void) | null; progress: string | null; zoom: PdfZoom | null;
}) {
  const { paper, view, canPdf, canFlow, costs, mode, canTranslate, canParallel, narrow, onMode, toc, panel, facets, onView, onStatus, onPure, onHelp, onTranslateAll, onExportPdf, onSearchPdf, onReparse, progress, zoom } = props;
  const { ui, msg, t } = useI18n();
  const layout = view === "pdf" && canParallel;
  const modeRef = useIndicator<HTMLDivElement>();
  const small = [publicationByline(paper), ...publicationBadges(paper.publication, ui), fulltextLabel(paper, ui)].filter(Boolean).join(" · ");
  return (
    <header className="bar">
      <button className="ghost iconbtn" onClick={() => goBack(paths.today)} title={msg.reader.backToList} aria-label={msg.reader.backToList}><ArrowLeft size={16} aria-hidden /></button>
      {toc.available && (
        <button className="ghost iconbtn" aria-pressed={toc.open} onClick={toc.toggle} title={msg.reader.tocBtnTitle} aria-label={msg.reader.tocBtnLabel}><PanelLeft size={16} aria-hidden /></button>
      )}
      <div className="title" title={paper.title}>{paper.title}{small && <small>{small}</small>}</div>
      <PublicationDetails paper={paper} inHeader />
      {canTranslate && (
        <div className="seg" role="group" aria-label={msg.settings.translateDefaultTitle} ref={modeRef}>
          <button aria-pressed={mode === "off"} onClick={() => onMode("off")}>{msg.settings.translateOff}</button>
          {layout && !narrow && (
            <button aria-pressed={mode === "parallel"} title={msg.reader.parallelTitle} onClick={() => onMode("parallel")}>{msg.settings.translateParallel}</button>
          )}
          {layout && (
            <button aria-pressed={mode === "overlay"} title={msg.reader.overlayTitle} onClick={() => onMode("overlay")}>{msg.settings.translateOverlay}</button>
          )}
          {!layout && (
            <button aria-pressed={mode === "column"} title={msg.reader.columnTitle} onClick={() => onMode("column")}>{msg.settings.translateColumn}</button>
          )}
        </div>
      )}
      {progress && <span className="tag" title={msg.reader.wholeTranslatingTitle}><Wait timer={false}>{progress}</Wait></span>}
      {onSearchPdf && (
        <button className="ghost iconbtn" onClick={onSearchPdf} title={t(msg.reader.findInPdf, { mod: MOD })} aria-label={t(msg.reader.findInPdf, { mod: MOD })}>
          <Search size={15} aria-hidden />
        </button>
      )}
      <DisplayMenu view={view} canPdf={canPdf} canFlow={canFlow} costs={costs} status={paper.reading?.status ?? null} zoom={zoom} facets={facets}
        onStatus={onStatus} onView={onView} onPure={onPure}
        note={layout && narrow ? msg.reader.narrowParallelNote : null}
        onTranslateAll={canTranslate ? onTranslateAll : null}
        onExportPdf={onExportPdf ?? null}
        onReparse={onReparse ?? null} />
      <button className="ghost iconbtn" aria-expanded={panel.open} aria-controls="reader-panel" onClick={panel.toggle} title={t(msg.reader.panelBtnTitle, { label: msg.nav.assistant })} aria-label={msg.nav.assistant}><PanelRight size={16} aria-hidden /></button>
      <button className="ghost iconbtn opt" onClick={onHelp} title={msg.reader.helpBtnTitle} aria-label={msg.reader.helpBtnLabel}><Keyboard size={16} aria-hidden /></button>
    </header>
  );
}
