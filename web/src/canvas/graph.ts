import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "../i18n/helpers.ts";
import type { CanvasEdge, CanvasNode, EdgeType, NoteTag, PaperBrief } from "./types";

export const EDGE_TYPES: readonly EdgeType[] = ["support", "rebut", "cause", "premise", "example", "contrast", "related"];
export const DIRECTED: ReadonlySet<EdgeType> = new Set<EdgeType>(["support", "rebut", "cause", "premise", "example"]);
export const NOTE_TAGS: readonly NoteTag[] = ["idea", "question", "gap", "conclusion"];

export function edgeLabel(type: EdgeType, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].canvas.edgeLabels[type];
}

export function tagLabel(tag: NoteTag, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].canvas.tagLabels[tag];
}

export interface Chain {
  nodes: ReadonlySet<string>;
  edges: ReadonlySet<string>;
}

function walk(start: string, edges: readonly CanvasEdge[], forward: boolean, nodes: Set<string>, used: Set<string>): void {
  const queue = [start];
  while (queue.length) {
    const current = queue.shift() as string;
    for (const edge of edges) {
      const directed = DIRECTED.has(edge.type);
      const from = forward ? edge.source_id : edge.target_id;
      const to = forward ? edge.target_id : edge.source_id;
      let next: string | null = from === current ? to : null;
      if (!directed && next === null && to === current) next = from;
      if (next === null) continue;
      used.add(edge.id);
      if (!nodes.has(next)) { nodes.add(next); queue.push(next); }
    }
  }
}

export function chainOf(nodeId: string, edges: readonly CanvasEdge[]): Chain {
  const nodes = new Set([nodeId]);
  const used = new Set<string>();
  walk(nodeId, edges, false, nodes, used);
  walk(nodeId, edges, true, nodes, used);
  return { nodes, edges: used };
}

export function incident(nodeId: string, edges: readonly CanvasEdge[]): Chain {
  const hit = edges.filter((edge) => edge.source_id === nodeId || edge.target_id === nodeId);
  return { nodes: new Set([nodeId]), edges: new Set(hit.map((edge) => edge.id)) };
}

export function shortTitle(title: string, max = 24): string {
  const head = title.split(/[:：]/)[0].trim();
  return head.length <= max ? head : head.slice(0, max - 1) + "…";
}

export function paperName(node: Pick<CanvasNode, "label" | "paper_id">, papers: ReadonlyMap<string, PaperBrief>, ui: UILanguage = getUILanguage()): string {
  if (node.label) return node.label;
  const paper = node.paper_id ? papers.get(node.paper_id) : undefined;
  return paper ? shortTitle(paper.title) : MESSAGES[ui].canvas.defaultPaperName;
}

export function nodeText(node: CanvasNode, papers: ReadonlyMap<string, PaperBrief>, ui: UILanguage = getUILanguage()): string {
  if (node.kind === "paper") return paperName(node, papers, ui);
  const c = MESSAGES[ui].canvas;
  if (node.kind === "excerpt") return formatMessage(c.quoteWrap, { quote: node.quote ?? "" });
  if (node.kind === "frame") return node.name ?? c.defaultFrameName;
  return node.text?.trim() || c.emptyNoteText;
}

export interface OutlineItem {
  node: CanvasNode;
  via: CanvasEdge | null;
  children: OutlineItem[];
  repeated: boolean;
}

function grow(node: CanvasNode, via: CanvasEdge | null, byId: ReadonlyMap<string, CanvasNode>, edges: readonly CanvasEdge[], path: ReadonlySet<string>): OutlineItem {
  if (path.has(node.id)) return { node, via, children: [], repeated: true };
  const inward = edges.filter((edge) => edge.target_id === node.id || (!DIRECTED.has(edge.type) && edge.source_id === node.id));
  const nextPath = new Set(path).add(node.id);
  const children = inward.flatMap((edge) => {
    const other = byId.get(edge.target_id === node.id ? edge.source_id : edge.target_id);
    return other && other.id !== node.id ? [grow(other, edge, byId, edges, nextPath)] : [];
  });
  return { node, via, children, repeated: false };
}

export function outline(nodes: readonly CanvasNode[], edges: readonly CanvasEdge[]): { roots: OutlineItem[]; rest: CanvasNode[] } {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const order: NoteTag[] = ["conclusion", "question", "gap"];
  const roots = order.flatMap((tag) => nodes.filter((node) => node.kind === "note" && node.tag === tag)).map((node) => grow(node, null, byId, edges, new Set()));
  const seen = new Set<string>();
  const mark = (item: OutlineItem) => { seen.add(item.node.id); item.children.forEach(mark); };
  roots.forEach(mark);
  const rest = nodes.filter((node) => node.kind !== "frame" && !seen.has(node.id));
  return { roots, rest };
}

export interface Box { x: number; y: number; w: number; h: number }

export function borderPoint(box: Box, toward: { x: number; y: number }, gap = 6): { x: number; y: number } {
  const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
  const dx = toward.x - cx, dy = toward.y - cy;
  if (!dx && !dy) return { x: cx, y: cy };
  const tx = dx ? (box.w / 2 + gap) / Math.abs(dx) : Infinity;
  const ty = dy ? (box.h / 2 + gap) / Math.abs(dy) : Infinity;
  const t = Math.min(tx, ty);
  return { x: cx + dx * t, y: cy + dy * t };
}

export function arrowHead(from: { x: number; y: number }, to: { x: number; y: number }, length = 10, half = 5): string {
  const angle = Math.atan2(to.y - from.y, to.x - from.x);
  const bx = to.x - Math.cos(angle) * length, by = to.y - Math.sin(angle) * length;
  const nx = -Math.sin(angle) * half, ny = Math.cos(angle) * half;
  return `M${to.x} ${to.y}L${bx + nx} ${by + ny}L${bx - nx} ${by - ny}Z`;
}

const CARD: Record<Exclude<CanvasNode["kind"], "frame">, { w: number; h: number }> = { paper: { w: 232, h: 120 }, excerpt: { w: 252, h: 150 }, note: { w: 224, h: 96 } };

export function freeSpot(nodes: readonly Pick<CanvasNode, "x" | "y" | "kind">[], at: { x: number; y: number }, size = { w: 252, h: 150 }): { x: number; y: number } {
  const gap = 24;
  const hits = (p: { x: number; y: number }) => nodes.some((n) => {
    if (n.kind === "frame") return false;
    const other = CARD[n.kind];
    return p.x < n.x + other.w + gap && p.x + size.w + gap > n.x && p.y < n.y + other.h + gap && p.y + size.h + gap > n.y;
  });
  for (let i = 0; i < 60; i++) {
    const spot = { x: at.x + (i % 3) * (size.w + gap * 2), y: at.y + Math.floor(i / 3) * (size.h + gap * 2) };
    if (!hits(spot)) return spot;
  }
  return at;
}

export function inside(frame: Box, card: Box): boolean {
  const cx = card.x + card.w / 2, cy = card.y + card.h / 2;
  return cx > frame.x && cx < frame.x + frame.w && cy > frame.y && cy < frame.y + frame.h;
}
