// 原版视图的一页：PDFium 渲染（低清底图 + 分块高清），字形选字层，再叠加段落区域、用户高亮、覆盖的译文；并排时右边另画一页译文。
// 叠加物都按页面千分比坐标定位，和页面实际尺寸无关。
import { PagePointerProvider } from "@embedpdf/plugin-interaction-manager/react";
import { RenderLayer } from "@embedpdf/plugin-render/react";
import { SearchLayer } from "@embedpdf/plugin-search/react";
import { SelectionLayer } from "@embedpdf/plugin-selection/react";
import { TilingLayer } from "@embedpdf/plugin-tiling/react";
import { X } from "lucide-react";
import type { FlowTranslation } from "./FlowView";
import { useI18n } from "./i18n";
import type { FacetHighlight } from "./topicExport";
import { TranslatedLayer, type BlockAction } from "./TranslatedLayer";
import { ZhText } from "./TranslationView";
import type { Annotation, BBox, Block } from "./types";
import { Wait } from "./Wait";

export type { BlockAction } from "./TranslatedLayer";
export type Focus = { block: number | null; page: number; nonce: number };

export const DOC_ID = "paper";
export const COLUMN_GAP = 20;
const pct = (v: number) => `${(v / 10).toFixed(2)}%`;
export const isBody = (b: Block) => b.kind === "text" && b.bbox !== null;

/** 鼠标所在的正文段落。右侧留出按钮区，移到按钮上不会丢失悬停。 */
export function hitBlock(blocks: Block[], page: number, x: number, y: number): Block | undefined {
  return blocks.find((b) => {
    if (b.page !== page || !isBody(b) || !b.bbox) return false;
    const [x0, y0, x1, y1] = b.bbox;
    return x >= x0 - 10 && x <= x1 + 90 && y >= y0 - 6 && y <= y1 + 6;
  });
}

const FIXED_KINDS = new Set(["figure", "table", "equation", "code"]);
const obstaclesOf = (blocks: Block[]): BBox[] => blocks.filter((b) => b.bbox && FIXED_KINDS.has(b.kind)).map((b) => b.bbox!);

interface Pairing {
  hovered: number | null; selected: number | null;
  onHover: (index: number | null) => void; onSelect: (index: number | null) => void;
}

function ParallelPage({ index, width, height, blocks, tr, pairing, onAction }: {
  index: number; width: number; height: number; blocks: Block[]; tr: FlowTranslation; pairing: Pairing;
  onAction: (action: BlockAction, block: Block) => void;
}) {
  const { msg, t } = useI18n();
  const onPage = blocks.filter((b) => b.page === index);
  return (
    <div className="page ppage" style={{ position: "absolute", top: 0, left: width + COLUMN_GAP, width, height }} aria-label={t(msg.reader.parallelPageAria, { n: index + 1 })}>
      <RenderLayer documentId={DOC_ID} pageIndex={index} scale={1} className="pdf-base" />
      <TranslatedLayer variant="parallel" blocks={onPage.filter((b) => b.translatable && b.bbox)} obstacles={obstaclesOf(onPage)}
        pageWidth={width} pageHeight={height} tr={tr} hovered={pairing.hovered} selected={pairing.selected}
        onHover={pairing.onHover} onSelect={pairing.onSelect} onAction={onAction} />
    </div>
  );
}

export type { Pairing as PagePairing };

export function PdfPage(props: {
  index: number; width: number; height: number; blocks: Block[]; annotations: Annotation[]; facets?: FacetHighlight[];
  hovered: number | null; focused: number | null; onAction: (action: BlockAction, block: Block) => void;
  tr: FlowTranslation; pairing: Pairing; canAsk: boolean;
}) {
  const { msg, t } = useI18n();
  const { index, width, height, blocks, annotations, facets = [], hovered, focused, onAction, tr, pairing, canAsk } = props;
  const enhanced = tr.overlay || tr.parallel;
  const rects = annotations.filter((a) => a.page === index).flatMap((a) => a.rects.map((r, k) => ({ r, key: `${a.id}-${k}` })));
  const pageFacets = facets.filter((f) => f.page === index);
  return (
    <div className="page" data-p={index} style={{ width, height }}>
      {/* 指针事件交给 PDF 引擎：按字形选字 */}
      <PagePointerProvider documentId={DOC_ID} pageIndex={index} style={{ position: "absolute", inset: 0 }}>
        <RenderLayer documentId={DOC_ID} pageIndex={index} scale={1} className="pdf-base" />
        <TilingLayer documentId={DOC_ID} pageIndex={index} style={{ position: "absolute", inset: 0 }} />
        <SelectionLayer documentId={DOC_ID} pageIndex={index} />
      </PagePointerProvider>
      <SearchLayer documentId={DOC_ID} pageIndex={index} style={{ position: "absolute", inset: 0, pointerEvents: "none", zIndex: 2 }} />
      {rects.map(({ r, key }) => (
        <div key={key} className="uhl" style={{ left: pct(r[0]), top: pct(r[1]), width: pct(r[2]), height: pct(r[3]) }} />
      ))}
      {blocks.filter((b) => b.page === index && b.bbox && b.kind !== "reference").map((b) => {
        const [x0, y0, x1, y1] = b.bbox!;
        const pop = tr.open.has(b.index) && !enhanced;
        const facet = pageFacets.find((f) =>
          (f.bbox && f.bbox.every((v, i) => v === b.bbox![i])) || b.text.replace(/\s+/g, " ").includes(f.quote.replace(/\s+/g, " ")),
        );
        const facetCls = facet ? `f-${facet.kind === "innovation" ? "novelty" : facet.kind}` : "";
        const cls = ["ov", facetCls, hovered === b.index || pairing.selected === b.index ? "hov" : "", focused === b.index ? "focus" : "", pop ? "has-pop" : ""].join(" ");
        return (
          <div key={b.index} id={`o-${b.index}`} className={cls} style={{ left: pct(x0), top: pct(y0), width: pct(x1 - x0), height: pct(y1 - y0) }}>
            {isBody(b) && (
              <div className="acts">
                {!enhanced && (
                  <button
                    disabled={!b.translatable}
                    title={b.translatable ? msg.reader.translateThisBtn : msg.reader.noTranslationNeededBtn}
                    onClick={() => tr.onToggle(b.index)}
                  >
                    {msg.reader.transBtnShort}
                  </button>
                )}
                {canAsk && <button onClick={() => onAction("ask", b)}>{msg.reader.askBtnShort}</button>}
                <button onClick={() => onAction("note", b)}>{msg.reader.noteBtnShort}</button>
              </div>
            )}
            {pop && (
              <div className="pop" style={{ top: "calc(100% + 8px)" }}>
                <button className="x iconx" aria-label={msg.common.close} onClick={() => tr.onToggle(b.index)}><X size={15} aria-hidden /></button>
                <div style={{ fontSize: 14.5, lineHeight: 1.75 }}>
                  <ZhText index={b.index} translations={tr.translations} pairing={tr.pairing} idle={<Wait>{msg.reader.translatingInline}</Wait>} />
                </div>
              </div>
            )}
          </div>
        );
      })}
      {tr.overlay && (
        <TranslatedLayer variant="overlay" blocks={blocks.filter((b) => b.page === index && b.translatable && b.bbox)}
          obstacles={obstaclesOf(blocks.filter((b) => b.page === index))} pageWidth={width} pageHeight={height} tr={tr}
          hovered={hovered} selected={null} onHover={pairing.onHover} onSelect={pairing.onSelect} onAction={onAction} />
      )}
      <span className="no">{t(msg.common.pageNumber, { n: index + 1 })}</span>
      {tr.parallel && <ParallelPage index={index} width={width} height={height} blocks={blocks} tr={tr} pairing={pairing} onAction={onAction} />}
    </div>
  );
}
