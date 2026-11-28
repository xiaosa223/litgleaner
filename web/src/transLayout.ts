import type { BBox } from "./types";

export interface LayoutItem {
  index: number;
  bbox: BBox;
  need: number;
}

export interface Placed {
  top: number;
  height: number;
  clamped: boolean;
}

const overlap = (a0: number, a1: number, b0: number, b1: number) => Math.min(a1, b1) - Math.max(a0, b0);

export function columnsOf(items: LayoutItem[]): LayoutItem[][] {
  const width = (it: LayoutItem) => it.bbox[2] - it.bbox[0];
  const together = (a: LayoutItem, b: LayoutItem) =>
    overlap(a.bbox[0], a.bbox[2], b.bbox[0], b.bbox[2]) > 0.5 * Math.max(width(a), width(b));
  const columns: LayoutItem[][] = [];
  for (const it of [...items].sort((a, b) => a.bbox[0] - b.bbox[0] || a.bbox[1] - b.bbox[1])) {
    const host = columns.find((column) => column.some((member) => together(member, it)));
    if (host) host.push(it);
    else columns.push([it]);
  }
  return columns.map((column) => [...column].sort((a, b) => a.bbox[1] - b.bbox[1]));
}

const SNAP = 40;

const width = (it: LayoutItem) => it.bbox[2] - it.bbox[0];

/** 每块的右边：接近所在栏右缘的对齐到栏右缘（文字层估算的右边在两端对齐时偏窄），明显更窄的保持原宽。只和左边对齐、宽度相近的块比，跨栏或居中的块（版权说明）不算栏。 */
export function columnRights(items: LayoutItem[]): Map<number, number> {
  return new Map(columnsOf(items).flatMap((column) => column.map((it): [number, number] => {
    const peers = column.filter((m) => Math.abs(m.bbox[0] - it.bbox[0]) <= SNAP && width(m) <= width(it) + 2 * SNAP);
    const edge = Math.max(...peers.map((m) => m.bbox[2]));
    return [it.index, edge - it.bbox[2] <= SNAP ? edge : it.bbox[2]];
  })));
}

function placeColumn(column: LayoutItem[], obstacles: BBox[], limit: number, gap: number): [number, Placed][] {
  const x0 = Math.min(...column.map((it) => it.bbox[0]));
  const x1 = Math.max(...column.map((it) => it.bbox[2]));
  const blockers = obstacles.filter((o) => overlap(x0, x1, o[0], o[2]) > 0).sort((a, b) => a[1] - b[1]);
  let bottom = -Infinity;
  return column.map((it) => {
    const [, y0, , y1] = it.bbox;
    const own = y1 - y0;
    const want = Math.max(own, it.need);
    const around = blockers.filter((o) => !(overlap(o[1], o[3], y0, y1) > 0 && overlap(o[0], o[2], it.bbox[0], it.bbox[2]) > 0));
    let top = Math.max(y0, bottom + gap);
    for (const o of around) if (top >= o[1] && top < o[3]) top = o[3] + gap;
    const below = around.filter((o) => o[1] >= top).map((o) => o[1] - gap);
    const ceiling = Math.min(limit, ...below);
    const placed: Placed = top + want <= ceiling ? { top, height: want, clamped: false }
      : ceiling - top >= own ? { top, height: ceiling - top, clamped: true }
      : { top: y0, height: own, clamped: it.need > own };
    bottom = placed.top + placed.height;
    return [it.index, placed];
  });
}

export function overlayLineHeight(ownHeightPx: number, fontSizePx: number, lineCount: number): number {
  if (ownHeightPx <= 0 || fontSizePx <= 0 || lineCount <= 1) return 1.35;
  const raw = ownHeightPx / (lineCount * fontSizePx);
  return Math.round(Math.min(1.48, Math.max(1.2, raw)) * 100) / 100;
}

export function layoutTranslated(items: LayoutItem[], obstacles: BBox[], limit = 1000, gap = 4): Map<number, Placed> {
  return new Map(columnsOf(items).flatMap((column) => placeColumn(column, obstacles, limit, gap)));
}
