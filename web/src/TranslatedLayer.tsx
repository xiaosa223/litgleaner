import { Copy, MessageSquare, NotebookPen, RotateCw } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { fitFontSize, overlayBaseSize, pageFontSize } from "./fit";
import type { FlowTranslation } from "./FlowView";
import { useI18n } from "./i18n";
import { rich } from "./text";
import { columnRights, layoutTranslated, overlayLineHeight, type LayoutItem } from "./transLayout";
import type { BBox, Block } from "./types";
import { Wait } from "./Wait";

export type LayerVariant = "overlay" | "parallel";
export type BlockAction = "ask" | "note";

const MIN_RATIO = 0.7;
const pct = (v: number) => `${(v / 10).toFixed(3)}%`;

interface Shown { block: Block; sentences: string[]; warn: boolean }

function shownBlocks(blocks: Block[], tr: FlowTranslation): Shown[] {
  const t = tr.translations;
  return blocks.flatMap((block) => {
    const live = t.live.get(block.index);
    if (live) return [{ block, sentences: [live], warn: false }];
    const done = t.done.get(block.index);
    if (live !== undefined || !done || done.sentences.length === 0) return [];
    return [{ block, sentences: done.sentences, warn: !done.verified || done.stale }];
  });
}

const bboxOf = (element: HTMLElement) => JSON.parse(element.dataset.bbox ?? "[0,0,0,0]") as BBox;

function fittedSizes(elements: HTMLElement[], base: number): number[] {
  return elements.map((element) => {
    const [, y0, , y1] = bboxOf(element);
    element.style.height = pct(y1 - y0);
    const fits = (size: number) => {
      element.style.fontSize = `${size}px`;
      return element.scrollHeight <= element.clientHeight + 1;
    };
    return fitFontSize(fits, base, base * MIN_RATIO);
  });
}

function arrange(root: HTMLElement, pageWidth: number, pageHeight: number, obstacles: BBox[]): void {
  const elements = [...root.querySelectorAll<HTMLElement>(".tl")];
  const base = overlayBaseSize(pageWidth);
  const size = pageFontSize(fittedSizes(elements, base), base);
  const items: LayoutItem[] = elements.map((element) => {
    const bbox = bboxOf(element);
    element.style.fontSize = `${size}px`;
    element.style.lineHeight = "1.35";
    element.style.height = "auto";
    const lines = Math.max(1, Math.round(element.scrollHeight / (size * 1.35)));
    const ownPx = ((bbox[3] - bbox[1]) / 1000) * pageHeight;
    element.style.lineHeight = String(overlayLineHeight(ownPx, size, lines));
    return { index: Number(element.dataset.i), bbox, need: (element.scrollHeight / pageHeight) * 1000 };
  });
  const byIndex = new Map(elements.map((element) => [Number(element.dataset.i), element]));
  for (const [index, placed] of layoutTranslated(items, obstacles)) {
    const element = byIndex.get(index)!;
    element.style.top = pct(placed.top);
    element.style.height = pct(placed.height);
    element.classList.toggle("clamped", placed.clamped);
  }
}

function Toolbar({ shown, onAction, onRetranslate }: {
  shown: Shown; onAction: (action: BlockAction, block: Block) => void; onRetranslate: () => void;
}) {
  const { msg } = useI18n();
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1500);
    return () => window.clearTimeout(timer);
  }, [copied]);
  const copy = () => void navigator.clipboard.writeText(shown.sentences.join("")).then(() => setCopied(true), () => undefined);
  const [x0, , x1] = shown.block.bbox!;
  return (
    <div className="tl-bar" role="toolbar" aria-label={msg.reader.layerToolbarAria} style={{ left: pct(x0), width: pct(x1 - x0) }}
      onMouseDown={(event) => event.stopPropagation()}>
      <button onClick={onRetranslate} title={msg.reader.layerRetranslateTitle}><RotateCw size={14} aria-hidden />{msg.reader.layerRetranslate}</button>
      <button onClick={() => onAction("ask", shown.block)}><MessageSquare size={14} aria-hidden />{msg.reader.layerAsk}</button>
      <button onClick={copy}><Copy size={14} aria-hidden />{copied ? msg.reader.layerCopied : msg.reader.layerCopy}</button>
      <button onClick={() => onAction("note", shown.block)}><NotebookPen size={14} aria-hidden />{msg.reader.layerNote}</button>
    </div>
  );
}

export function TranslatedLayer({ blocks, obstacles, pageWidth, pageHeight, tr, variant, hovered, selected, onHover, onSelect, onAction }: {
  blocks: Block[]; obstacles: BBox[]; pageWidth: number; pageHeight: number; tr: FlowTranslation; variant: LayerVariant;
  hovered: number | null; selected: number | null; onHover: (index: number | null) => void;
  onSelect: (index: number | null) => void; onAction: (action: BlockAction, block: Block) => void;
}) {
  const { msg, t: format } = useI18n();
  const root = useRef<HTMLDivElement>(null);
  const t = tr.translations;
  const shown = shownBlocks(blocks, tr);
  const rights = columnRights(blocks.map((b) => ({ index: b.index, bbox: b.bbox!, need: 0 })));
  const placedBox = (block: Block): BBox => {
    const [x0, y0, x1, y1] = block.bbox!;
    return [x0, y0, rights.get(block.index) ?? x1, y1];
  };
  const span = (block: Block) => {
    const [x0, , x1] = placedBox(block);
    return { left: pct(x0), width: pct(x1 - x0) };
  };
  const signature = shown.map((s) => `${s.block.index}:${s.sentences.join("")}`).join("|");
  const obstacleKey = JSON.stringify(obstacles);
  useLayoutEffect(() => {
    if (root.current) arrange(root.current, pageWidth, pageHeight, JSON.parse(obstacleKey) as BBox[]);
  }, [signature, pageWidth, pageHeight, obstacleKey]);
  const anchor = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const target = root.current?.querySelector<HTMLElement>(`.tl[data-i="${selected}"]`);
    if (anchor.current && target) anchor.current.style.top = target.style.top;
  }, [selected, signature, pageWidth, pageHeight, obstacleKey]);
  const pending = blocks.filter((b) => !t.done.has(b.index) && !t.live.has(b.index));
  const active = shown.find((s) => s.block.index === selected);
  const translating = new Set([...t.live.keys()]);
  return (
    <div ref={root} className={`tl-layer ${variant}`}>
      {variant === "parallel" && pending.map((b) => {
        const [x0, y0, x1, y1] = b.bbox!;
        return <div key={`f${b.index}`} className={`tl-faded${translating.has(b.index) ? " running" : ""}`}
          style={{ left: pct(x0), top: pct(y0), width: pct(x1 - x0), height: pct(y1 - y0) }} />;
      })}
      {pending.length > 0 && (
        <button className="ghost tl-page" onClick={() => t.translateAll(pending.map((b) => b.index))} title={msg.reader.layerTranslatePageTitle}>
          {format(msg.reader.layerTranslatePageBtn, { n: pending.length })}
        </button>
      )}
      {shown.map(({ block }) => {
        const [, y0, , y1] = block.bbox!;
        return <div key={`m${block.index}`} className={`tl-mask${hovered === block.index ? " hov" : ""}`}
          style={{ ...span(block), top: pct(y0), height: pct(y1 - y0) }} />;
      })}
      {shown.map(({ block, sentences, warn }) => {
        const [, y0] = block.bbox!;
        const cls = ["tl", warn ? "warn" : "", hovered === block.index ? "hov" : "", selected === block.index ? "sel" : "",
          t.live.has(block.index) ? "running" : ""].filter(Boolean).join(" ");
        return (
          <div key={block.index} className={cls} data-i={block.index} data-bbox={JSON.stringify(placedBox(block))}
            style={{ ...span(block), top: pct(y0) }}
            onMouseEnter={() => onHover(block.index)} onMouseLeave={() => onHover(null)}
            {...(variant === "parallel" ? {
              role: "button", tabIndex: 0, "aria-pressed": selected === block.index,
              onClick: () => onSelect(selected === block.index ? null : block.index),
              onKeyDown: (event: React.KeyboardEvent) => {
                if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(selected === block.index ? null : block.index); }
              },
            } : {})}>
            {sentences.map((s, k) => <span key={k}>{rich(s)} </span>)}
            {t.live.has(block.index) && <Wait timer={false}>{null}</Wait>}
          </div>
        );
      })}
      {blocks.filter((b) => t.errors.has(b.index)).map((b) => (
        <button key={`e${b.index}`} className="tl-mark" style={{ left: pct(b.bbox![2]), top: pct(b.bbox![1]) }}
          title={t.errors.get(b.index)} onClick={() => t.translate(b.index)}>{msg.common.retry}</button>
      ))}
      {active && variant === "parallel" && (
        <div className="tl-bar-anchor" ref={anchor}>
          <Toolbar shown={active} onAction={onAction} onRetranslate={() => t.translate(active.block.index)} />
        </div>
      )}
    </div>
  );
}
