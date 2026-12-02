import { EdgeLabelRenderer, useInternalNode, useViewport, type Edge, type EdgeProps, type InternalNode } from "@xyflow/react";
import { ArrowLeftRight, CircleCheck, Link2, MessageSquareText, Trash2 } from "lucide-react";
import { useI18n } from "../i18n";
import { useCanvasUi } from "./context";
import { DIRECTED, edgeLabel, EDGE_TYPES, arrowHead, borderPoint, type Box } from "./graph";
import type { CanvasEdge } from "./types";

export type RelationData = { edge: CanvasEdge };
export type RelationLink = Edge<RelationData, "relation">;

function box(node: InternalNode): Box {
  const { x, y } = node.internals.positionAbsolute;
  return { x, y, w: node.measured.width ?? 0, h: node.measured.height ?? 0 };
}

function EdgeBar({ edge, x, y }: { edge: CanvasEdge; x: number; y: number }) {
  const { msg, t, ui: uiLang } = useI18n();
  const ui = useCanvasUi();
  const paperOf = (id: string) => ui.view.nodes.find((n) => n.id === id)?.paper_id ?? null;
  const a = paperOf(edge.source_id), b = paperOf(edge.target_id);
  const name = (id: string) => ui.papers.get(id)?.title.split(/[:：]/)[0] ?? msg.canvas.defaultPaperName;
  const fact = a && b && a !== b
    ? (ui.view.citations.some((c) => c.citing_paper_id === a && c.cited_paper_id === b)
      ? t(msg.canvas.edgeCitationFact, { a: name(a), b: name(b) })
      : ui.view.citations.some((c) => c.citing_paper_id === b && c.cited_paper_id === a)
        ? t(msg.canvas.edgeCitationFact, { a: name(b), b: name(a) })
        : null)
    : null;
  const { zoom } = useViewport();
  return (
    <div className="cv-bar cv-edgebar nodrag nopan" role="toolbar" aria-label={msg.canvas.edgeToolbarAria}
      style={{ transform: `translate(${x}px, ${y}px) scale(${1 / zoom}) translate(-50%, calc(-100% - 18px))`, transformOrigin: "0 0" }}>
      {EDGE_TYPES.map((type, i) => {
        const label = edgeLabel(type, uiLang);
        return (
          <button key={type} className={`cv-b${type === "rebut" ? " cv-rebut" : ""}`} aria-pressed={edge.type === type} title={t(msg.canvas.edgeTypeShortcut, { label, n: i + 1 })}
            onClick={() => void ui.store.patchEdge(edge.id, { type })}>{label}</button>
        );
      })}
      <span className="cv-sep" />
      {DIRECTED.has(edge.type) && <button className="cv-b" title={msg.canvas.edgeFlip} aria-label={msg.canvas.edgeFlip} onClick={() => void ui.store.patchEdge(edge.id, { flip: true })}><ArrowLeftRight size={14} aria-hidden /></button>}
      <input key={edge.id + (edge.reason ?? "")} className="cv-input cv-reason" id="cv-reason" defaultValue={edge.reason ?? ""} maxLength={300} placeholder={msg.canvas.edgeReasonPlaceholder} aria-label={msg.canvas.edgeReasonAria}
        onBlur={(e) => void ui.store.patchEdge(edge.id, { reason: e.target.value.trim() || null })}
        onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") e.currentTarget.value = edge.reason ?? ""; if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }} />
      {edge.type === "rebut" && <button className="cv-b" aria-pressed={edge.answered} onClick={() => void ui.store.patchEdge(edge.id, { answered: !edge.answered })}><CircleCheck size={14} aria-hidden />{msg.canvas.edgeAnswered}</button>}
      {fact && <><span className="cv-sep" /><span className="cv-fact" title={msg.canvas.edgeFactTitle}><Link2 size={12} aria-hidden />{fact}</span></>}
      <span className="cv-sep" />
      <button className="cv-b" title={msg.canvas.edgeDeleteTitle} aria-label={msg.canvas.edgeDeleteAria} onClick={() => void ui.store.removeEdge(edge.id)}><Trash2 size={14} aria-hidden /></button>
    </div>
  );
}

export function RelationEdge({ id, source, target, data, selected }: EdgeProps<RelationLink>) {
  const { msg, t, ui: uiLang } = useI18n();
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
  const label = edgeLabel(edge.type, uiLang);
  return (
    <>
      <g className={`cv-edge t-${edge.type}${state}`}>
        <path d={path} className="cv-edge-hit" />
        <path d={path} className="cv-edge-line" />
        {DIRECTED.has(edge.type) && <path d={arrowHead(pa, pb)} className="cv-edge-head" />}
      </g>
      <EdgeLabelRenderer>
        <button className={`cv-elabel t-${edge.type}${state} nodrag nopan`} style={{ transform: `translate(-50%, -50%) translate(${mid.x}px, ${mid.y}px)` }}
          title={label + (edge.reason ? t(msg.canvas.edgeReasonSuffix, { reason: edge.reason }) : "")} onClick={() => ui.selectEdge(id)}>
          {edge.type === "rebut" && edge.answered && <CircleCheck size={11} aria-label={msg.canvas.edgeAnswered} className="cv-ok" />}
          {label}
          {reason ? <span className="cv-reason-text">· {reason}</span> : edge.reason ? <MessageSquareText size={11} aria-hidden /> : null}
        </button>
        {selected && ui.selectedEdge === id && <EdgeBar edge={edge} x={mid.x} y={mid.y} />}
      </EdgeLabelRenderer>
    </>
  );
}

export const edgeTypes = { relation: RelationEdge };
