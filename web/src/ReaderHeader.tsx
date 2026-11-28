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

const STATUS_OPTIONS: [ReadingStatus, string][] = [["queued", "待读"], ["reading", "在读"], ["read", "已读"], ["abandoned", "放弃"]];

function DisplayMenuContent(props: {
  view: View; canPdf: boolean; canFlow: boolean; costs: Costs | null; note: string | null;
  status: ReadingStatus | null; zoom: PdfZoom | null; facets: { available: boolean; on: boolean; toggle: () => void };
  onStatus: (status: ReadingStatus) => void; onView: (view: View) => void;
  onPure: () => void; onTranslateAll: (() => void) | null; onExportPdf?: ((mode: "translated" | "bilingual") => void) | null;
  onReparse?: (() => void) | null; onClose: () => void;
}) {
  const { view, canPdf, canFlow, costs, note, status, zoom, facets, onStatus, onView, onPure, onTranslateAll, onExportPdf, onReparse, onClose } = props;
  const { ui, msg } = useI18n();
  const viewRef = useIndicator<HTMLDivElement>();
  return (
    <div className="menu" role="group" aria-label={ui === "en" ? "Display settings" : "显示设置"}>
      <div className="menu-row">
        <span>{ui === "en" ? "View" : "视图"}</span>
        <div className="seg" ref={viewRef}>
          <button aria-pressed={view === "pdf"} disabled={!canPdf} title="保留 PDF 版式（1）" onClick={() => onView("pdf")}>{msg.reader.pdfView}</button>
          <button aria-pressed={view === "flow"} disabled={!canFlow} title="重排文字，适合小屏（2）" onClick={() => onView("flow")}>{msg.reader.flowView}</button>
        </div>
      </div>
      <div className="menu-row">
        <span>阅读状态</span>
        <select className="pick" aria-label="阅读状态" value={status ?? "reading"} onChange={(e) => onStatus(e.target.value as ReadingStatus)}>
          {STATUS_OPTIONS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </div>
      {facets.available && (
        <div className="menu-row">
          <span>分面高亮</span>
          <button className="ghost sm" aria-pressed={facets.on} onClick={facets.toggle}>{facets.on ? "已开启" : "开启"}</button>
        </div>
      )}
      {view === "pdf" && zoom && (
        <div className="menu-row">
          <span>缩放</span>
          <div className="seg" role="group" aria-label="PDF 缩放">
            <button title="缩小（-）" onClick={zoom.zoomOut}>−</button>
            <button title="适合页宽（0）" onClick={zoom.fitWidth}>{zoom.percent}%</button>
            <button title="放大（+）" onClick={zoom.zoomIn}>+</button>
          </div>
        </div>
      )}
      {note && <div className="menu-note">{note}</div>}
      {onTranslateAll && <button className="menu-item" onClick={() => { onTranslateAll(); onClose(); }}>{ui === "en" ? "Translate Full Text…" : "翻译全文…"}</button>}
      {onExportPdf && (
        <>
          <button className="menu-item" onClick={() => { onExportPdf("translated"); onClose(); }}>{msg.reader.exportTranslatedPdf}</button>
          <button className="menu-item" onClick={() => { onExportPdf("bilingual"); onClose(); }}>{msg.reader.exportBilingualPdf}</button>
        </>
      )}
      {onReparse && <button className="menu-item" onClick={() => { onReparse(); onClose(); }}>{msg.reader.reparse}</button>}
      <button className="menu-item" onClick={() => { onPure(); onClose(); }}>{ui === "en" ? "Source Only" : "回到纯原文"}<kbd>Esc</kbd></button>
      {costs && (
        <div className="menu-foot" title="模型花费（美元）">
          模型花费：{costs.paper_usd !== null && `本篇 $${costs.paper_usd.toFixed(3)} · `}本月 ${costs.month_usd.toFixed(2)}
        </div>
      )}
    </div>
  );
}

function DisplayMenu(props: Omit<Parameters<typeof DisplayMenuContent>[0], "onClose">) {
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
      <button className="ghost iconbtn" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} title="显示设置">
        <SlidersHorizontal size={15} aria-hidden /><span className="btn-lbl">显示</span>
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
  const { msg, t } = useI18n();
  const layout = view === "pdf" && canParallel;
  const modeRef = useIndicator<HTMLDivElement>();
  const small = [publicationByline(paper), ...publicationBadges(paper.publication), fulltextLabel(paper)].filter(Boolean).join(" · ");
  return (
    <header className="bar">
      <button className="ghost iconbtn" onClick={() => goBack(paths.today)} title={msg.reader.backToList} aria-label={msg.reader.backToList}><ArrowLeft size={16} aria-hidden /></button>
      {toc.available && (
        <button className="ghost iconbtn" aria-pressed={toc.open} onClick={toc.toggle} title="目录（[）" aria-label="目录"><PanelLeft size={16} aria-hidden /></button>
      )}
      <div className="title" title={paper.title}>{paper.title}{small && <small>{small}</small>}</div>
      <PublicationDetails paper={paper} inHeader />
      {canTranslate && (
        <div className="seg" role="group" aria-label={msg.settings.translateDefaultTitle} ref={modeRef}>
          <button aria-pressed={mode === "off"} onClick={() => onMode("off")}>{msg.settings.translateOff}</button>
          {layout && !narrow && (
            <button aria-pressed={mode === "parallel"} title="左边原文、右边同版式的译文页（T）；点一段可重译、提问、复制" onClick={() => onMode("parallel")}>{msg.settings.translateParallel}</button>
          )}
          {layout && (
            <button aria-pressed={mode === "overlay"} title="译文盖在原文位置上，保留版式；鼠标移到段落上看原文" onClick={() => onMode("overlay")}>{msg.settings.translateOverlay}</button>
          )}
          {!layout && (
            <button aria-pressed={mode === "column"} title="原文和译文逐段对照（T）；选中句子也可以单独翻译" onClick={() => onMode("column")}>{msg.settings.translateColumn}</button>
          )}
        </div>
      )}
      {progress && <span className="tag" title="后台整篇翻译"><Wait timer={false}>{progress}</Wait></span>}
      {onSearchPdf && (
        <button className="ghost iconbtn" onClick={onSearchPdf} title={t(msg.reader.findInPdf, { mod: MOD })} aria-label={t(msg.reader.findInPdf, { mod: MOD })}>
          <Search size={15} aria-hidden />
        </button>
      )}
      <DisplayMenu view={view} canPdf={canPdf} canFlow={canFlow} costs={costs} status={paper.reading?.status ?? null} zoom={zoom} facets={facets}
        onStatus={onStatus} onView={onView} onPure={onPure}
        note={layout && narrow ? "窗口宽度不足 1100 像素，并排暂不可用，译文用覆盖显示" : null}
        onTranslateAll={canTranslate ? onTranslateAll : null}
        onExportPdf={onExportPdf ?? null}
        onReparse={onReparse ?? null} />
      <button className="ghost iconbtn" aria-expanded={panel.open} aria-controls="reader-panel" onClick={panel.toggle} title={`${msg.nav.assistant} (])`} aria-label={msg.nav.assistant}><PanelRight size={16} aria-hidden /></button>
      <button className="ghost iconbtn opt" onClick={onHelp} title="快捷键（?）" aria-label="快捷键"><Keyboard size={16} aria-hidden /></button>
    </header>
  );
}
