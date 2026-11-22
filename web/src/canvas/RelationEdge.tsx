import { EdgeLabelRenderer, useInternalNode, useViewport, type Edge, type EdgeProps, type InternalNode } from "@xyflow/react";
import { ArrowLeftRight, CircleCheck, Link2, MessageSquareText, Trash2 } from "lucide-react";
import { useCanvasUi } from "./context";
import { DIRECTED, EDGE_LABEL, EDGE_TYPES, arrowHead, borderPoint, type Box } from "./graph";
import type { CanvasEdge } from "./types";

export type RelationData = { edge: CanvasEdge };
export type RelationLink = Edge<RelationData, "relation">;

function box(node: InternalNode): Box {
  const { x, y } = node.internals.positionAbsolute;
  return { x, y, w: node.measured.width ?? 0, h: node.measured.height ?? 0 };
}

function citationFact(edge: CanvasEdge, ui: ReturnType<typeof useCanvasUi>): string | null {
  const paperOf = (id: string) => ui.view.nodes.find((n) => n.id === id)?.paper_id ?? null;
  const a = paperOf(edge.source_id), b = paperOf(edge.target_id);
  if (!a || !b || a === b) return null;
  const name = (id: string) => ui.papers.get(id)?.title.split(/[:：]/)[0] ?? "论文";
  if (ui.view.citations.some((c) => c.citing_paper_id === a && c.cited_paper_id === b)) return `${name(a)} 引用了 ${name(b)}`;
  if (ui.view.citations.some((c) => c.citing_paper_id === b && c.cited_paper_id === a)) return `${name(b)} 引用了 ${name(a)}`;
  return null;
}

function EdgeBar({ edge, x, y }: { edge: CanvasEdge; x: number; y: number }) {
  const ui = useCanvasUi();
  const fact = citationFact(edge, ui);
  const { zoom } = useViewport();
  return (
    <div className="cv-bar cv-edgebar nodrag nopan" role="toolbar" aria-label="连线操作"
      style={{ transform: `translate(${x}px, ${y}px) scale(${1 / zoom}) translate(-50%, calc(-100% - 18px))`, transformOrigin: "0 0" }}>
      {EDGE_TYPES.map((type, i) => (
        <button key={type} className={`cv-b${type === "rebut" ? " cv-rebut" : ""}`} aria-pressed={edge.type === type} title={`${EDGE_LABEL[type]}（${i + 1}）`}
          onClick={() => void ui.store.patchEdge(edge.id, { type })}>{EDGE_LABEL[type]}</button>
      ))}
      <span className="cv-sep" />
      {DIRECTED.has(edge.type) && <button className="cv-b" title="反过来" aria-label="反过来" onClick={() => void ui.store.patchEdge(edge.id, { flip: true })}><ArrowLeftRight size={14} aria-hidden /></button>}
      <input key={edge.id + (edge.reason ?? "")} className="cv-input cv-reason" id="cv-reason" defaultValue={edge.reason ?? ""} maxLength={300} placeholder="为什么？（可不写）" aria-label="连线的理由"
        onBlur={(e) => void ui.store.patchEdge(edge.id, { reason: e.target.value.trim() || null })}
        onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") e.currentTarget.value = edge.reason ?? ""; if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }} />
      {edge.type === "rebut" && <button className="cv-b" aria-pressed={edge.answered} onClick={() => void ui.store.patchEdge(edge.id, { answered: !edge.answered })}><CircleCheck size={14} aria-hidden />已回应</button>}
      {fact && <><span className="cv-sep" /><span className="cv-fact" title="来自引用数据，不是模型判断"><Link2 size={12} aria-hidden />{fact}</span></>}
      <span className="cv-sep" />
      <button className="cv-b" title="删除连线（⌫）" aria-label="删除连线" onClick={() => void ui.store.removeEdge(edge.id)}><Trash2 size={14} aria-hidden /></button>
    </div>
  );
}

export function RelationEdge({ id, source, target, data, selected }: EdgeProps<RelationLink>) {
  const ui = useCanvasUi();
  const from = useInternalNode(source);
  const to = useInternalNode(target);
  if (!from || !to || !data) return null;
  const edge = data.edge;
  const a = box(from), b = box(to);
  const ca = { x: a.x + a.w / 2, y: a.y + a.h / 2 }, cb = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  const pa = borderPoint(a, cb), pb = borderPoint(b, ca);
  const path = `M${pa.x} ${pa.y}L${pb.x} ${pb.y}`;
  const mid = { x: (pa.x + pb.x) / 2, y: (pa.y + pb.y) / 2 };
  const on = ui.chain?.edges.has(id) ?? false;
  const state = `${on ? " on" : ""}${selected ? " sel" : ""}${ui.chain && ui.chainMode && !on ? " dim" : ""}`;
  const reason = edge.reason && ui.reasons ? (edge.reason.length > 16 ? edge.reason.slice(0, 16) + "…" : edge.reason) : null;
  return (
    <>
      <g className={`cv-edge t-${edge.type}${state}`}>
        <path d={path} className="cv-edge-hit" />
        <path d={path} className="cv-edge-line" />
        {DIRECTED.has(edge.type) && <path d={arrowHead(pa, pb)} className="cv-edge-head" />}
      </g>
      <EdgeLabelRenderer>
        <button className={`cv-elabel t-${edge.type}${state} nodrag nopan`} style={{ transform: `translate(-50%, -50%) translate(${mid.x}px, ${mid.y}px)` }}
          title={EDGE_LABEL[edge.type] + (edge.reason ? "：" + edge.reason : "")} onClick={() => ui.selectEdge(id)}>
          {edge.type === "rebut" && edge.answered && <CircleCheck size={11} aria-label="已回应" className="cv-ok" />}
          {EDGE_LABEL[edge.type]}
          {reason ? <span className="cv-reason-text">· {reason}</span> : edge.reason ? <MessageSquareText size={11} aria-hidden /> : null}
        </button>
        {selected && ui.selectedEdge === id && <EdgeBar edge={edge} x={mid.x} y={mid.y} />}
      </EdgeLabelRenderer>
    </>
  );
}

export const edgeTypes = { relation: RelationEdge };
