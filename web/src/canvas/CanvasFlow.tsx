import {
  ConnectionMode, MiniMap, Panel, ReactFlow, SelectionMode, useConnection, useEdgesState, useNodesState, useReactFlow, useViewport,
  type Connection, type FinalConnectionState, type OnNodeDrag,
} from "@xyflow/react";
import { useEffect, useMemo, useRef, useState, type DragEvent, type MouseEvent, type PointerEvent } from "react";
import { useI18n } from "../i18n";
import { ChecksPanel, ToolsPanel, ZoomPanel } from "./panels";
import { edgeTypes, type RelationLink } from "./RelationEdge";
import { nodeTypes, type CardNode } from "./nodes";
import { inside, type Box } from "./graph";
import type { CanvasUi } from "./context";
import { PAPER_DRAG, type CanvasTool } from "./drag";
import type { CanvasNode, LayoutItem } from "./types";

export { PAPER_DRAG };
const NOTE_W = 224;

function toCard(node: CanvasNode, previous: CardNode | undefined, frameAria: (name: string) => string): CardNode {
  const frame = node.kind === "frame";
  return {
    id: node.id,
    type: node.kind,
    position: previous?.dragging ? previous.position : { x: node.x, y: node.y },
    data: { node },
    selected: previous?.selected ?? false,
    measured: previous?.measured,
    zIndex: frame ? -1 : 0,
    dragHandle: frame ? ".cv-fname" : undefined,
    ...(frame ? { width: node.w ?? 400, height: node.h ?? 300 } : {}),
    ariaLabel: frame ? frameAria(node.name ?? "") : undefined,
  };
}

function ZoomClass({ host }: { host: React.RefObject<HTMLDivElement | null> }) {
  const { zoom } = useViewport();
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    el.classList.toggle("cv-far", zoom < 0.6);
    el.style.setProperty("--ik", String(Math.min(1 / zoom, 2.6)));
  }, [zoom, host]);
  return null;
}

export interface FlowProps {
  ui: CanvasUi;
  tool: CanvasTool;
  setTool: (tool: CanvasTool) => void;
  connectFrom: string | null;
  setConnectFrom: (id: string | null) => void;
  pending: React.MutableRefObject<{ kind: "edge" | "node"; id: string } | null>;
  tick: number;
  onSelection: (nodes: string[], edge: string | null) => void;
  onCreateNote: (at: { x: number; y: number }, link?: string) => void;
  onDropPaper: (paperId: string, at: { x: number; y: number }) => void;
}

export function CanvasFlow({ ui, tool, setTool, connectFrom, setConnectFrom, pending, tick, onSelection, onCreateNote, onDropPaper }: FlowProps) {
  const { msg, t } = useI18n();
  const flow = useReactFlow<CardNode, RelationLink>();
  const host = useRef<HTMLDivElement>(null);
  const linking = useConnection((c) => c.inProgress);
  const [nodes, setNodes, onNodesChange] = useNodesState<CardNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<RelationLink>([]);
  const [frameBox, setFrameBox] = useState<{ left: number; top: number; width: number; height: number } | null>(null);
  const frameStart = useRef<{ x: number; y: number } | null>(null);
  const drag = useRef<{ before: LayoutItem[]; carried: Map<string, { x: number; y: number }>; frames: Map<string, { x: number; y: number }> } | null>(null);
  const frameAriaTemplate = msg.canvas.frameAria;

  useEffect(() => {
    setNodes((previous) => {
      const byId = new Map(previous.map((n) => [n.id, n]));
      return ui.view.nodes.map((n) => toCard(n, byId.get(n.id), (name) => t(frameAriaTemplate, { name })));
    });
  }, [ui.view.nodes, setNodes, frameAriaTemplate, t]);

  useEffect(() => {
    setEdges((previous) => {
      const selected = new Set(previous.filter((e) => e.selected).map((e) => e.id));
      return ui.view.edges.map((edge) => ({
        id: edge.id, source: edge.source_id, target: edge.target_id, type: "relation", data: { edge }, selected: selected.has(edge.id),
      }));
    });
  }, [ui.view.edges, setEdges]);

  useEffect(() => {
    const want = pending.current;
    if (!want) return;
    const known = want.kind === "edge" ? ui.view.edges.some((e) => e.id === want.id) : ui.view.nodes.some((n) => n.id === want.id);
    if (!known) return;
    pending.current = null;
    setEdges((list) => list.map((e) => ({ ...e, selected: want.kind === "edge" && e.id === want.id })));
    setNodes((list) => list.map((n) => ({ ...n, selected: want.kind === "node" && n.id === want.id })));
    if (want.kind === "node") {
      const card = flow.getInternalNode(want.id);
      const area = host.current?.getBoundingClientRect();
      if (card && area) {
        const w = card.measured.width ?? 0, h = card.measured.height ?? 0;
        const { x, y } = card.internals.positionAbsolute;
        const topLeft = flow.flowToScreenPosition({ x, y });
        const bottomRight = flow.flowToScreenPosition({ x: x + w, y: y + h });
        const visible = topLeft.x >= area.left && topLeft.y >= area.top && bottomRight.x <= area.right && bottomRight.y <= area.bottom;
        if (!visible) void flow.setCenter(x + w / 2, y + h / 2, { zoom: Math.max(flow.getZoom(), 0.85), duration: 220 });
      }
    }
  }, [tick, ui.view.edges, ui.view.nodes, pending, setEdges, setNodes, flow]);

  useEffect(() => {
    const chosen = nodes.filter((n) => n.selected).map((n) => n.id);
    const edge = edges.find((e) => e.selected)?.id ?? null;
    onSelection(chosen, edge);
  }, [nodes, edges, onSelection]);

  const boxes = (): Map<string, Box> => new Map(nodes.map((n) => [n.id, { x: n.position.x, y: n.position.y, w: n.measured?.width ?? n.width ?? 0, h: n.measured?.height ?? n.height ?? 0 }]));

  const onNodeDragStart: OnNodeDrag<CardNode> = (_, __, dragged) => {
    const all = boxes();
    const carried = new Map<string, { x: number; y: number }>();
    const frames = new Map<string, { x: number; y: number }>();
    const draggedIds = new Set(dragged.map((n) => n.id));
    for (const frame of dragged.filter((n) => n.type === "frame")) {
      frames.set(frame.id, { ...frame.position });
      const area = all.get(frame.id) as Box;
      for (const n of nodes) if (n.type !== "frame" && !draggedIds.has(n.id) && inside(area, all.get(n.id) as Box)) carried.set(n.id, { ...n.position });
    }
    const before = [...dragged.map((n) => ({ id: n.id, x: n.position.x, y: n.position.y })), ...[...carried].map(([id, p]) => ({ id, ...p }))];
    drag.current = { before, carried, frames };
  };

  const onNodeDrag: OnNodeDrag<CardNode> = (_, __, dragged) => {
    const state = drag.current;
    if (!state || !state.carried.size) return;
    const frame = dragged.find((n) => state.frames.has(n.id));
    if (!frame) return;
    const start = state.frames.get(frame.id) as { x: number; y: number };
    const dx = frame.position.x - start.x, dy = frame.position.y - start.y;
    setNodes((list) => list.map((n) => { const p = state.carried.get(n.id); return p ? { ...n, position: { x: p.x + dx, y: p.y + dy } } : n; }));
  };

  const onNodeDragStop: OnNodeDrag<CardNode> = () => {
    const state = drag.current;
    drag.current = null;
    if (!state) return;
    const now = new Map(flow.getNodes().map((n) => [n.id, n.position]));
    const after = state.before.map((b) => ({ id: b.id, x: Math.round(now.get(b.id)?.x ?? b.x), y: Math.round(now.get(b.id)?.y ?? b.y) }));
    if (after.some((a, i) => a.x !== Math.round(state.before[i].x) || a.y !== Math.round(state.before[i].y))) void ui.store.moveNodes(state.before, after);
  };

  const onConnect = (connection: Connection) => {
    if (!connection.source || !connection.target || connection.source === connection.target) return;
    void ui.store.addEdge({ source_id: connection.source, target_id: connection.target, type: "related" }).then((edge) => { if (edge) ui.selectEdge(edge.id); });
  };

  const onConnectEnd = (event: MouseEvent | TouchEvent | globalThis.MouseEvent, state: FinalConnectionState) => {
    if (state.isValid || !state.fromNode || state.toNode) return;
    const point = "changedTouches" in event ? event.changedTouches[0] : event;
    const over = document.elementFromPoint(point.clientX, point.clientY)?.closest<HTMLElement>(".react-flow__node:not(.react-flow__node-frame)");
    const targetId = over?.dataset.id;
    if (targetId && targetId !== state.fromNode.id) {
      onConnect({ source: state.fromNode.id, target: targetId, sourceHandle: null, targetHandle: null });
      return;
    }
    const at = flow.screenToFlowPosition({ x: point.clientX, y: point.clientY });
    onCreateNote({ x: at.x - NOTE_W / 2, y: at.y - 20 }, state.fromNode.id);
  };

  const onPaneDouble = (event: MouseEvent) => {
    if (!(event.target as Element).classList.contains("react-flow__pane")) return;
    const at = flow.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    onCreateNote({ x: at.x - NOTE_W / 2, y: at.y - 24 });
  };

  const onDrop = (event: DragEvent) => {
    const paperId = event.dataTransfer.getData(PAPER_DRAG);
    if (!paperId) return;
    event.preventDefault();
    const at = flow.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    onDropPaper(paperId, { x: at.x - 116, y: at.y - 40 });
  };

  const isValidConnection = (c: Connection | RelationLink) => {
    const kinds = [c.source, c.target].map((id) => ui.view.nodes.find((n) => n.id === id)?.kind);
    return c.source !== c.target && !kinds.includes("frame") && !ui.view.edges.some((e) => e.source_id === c.source && e.target_id === c.target);
  };

  const miniColor = useMemo(() => (node: CardNode) => node.type === "note" ? "var(--user)" : node.type === "frame" ? "var(--fill)" : "var(--fill-2)", []);

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (tool !== "frame" || event.button !== 0 || !host.current) return;
    if ((event.target as Element).closest(".cv-bar, .cv-edgebar, .cv-float, .cv-peek, .cv-minimap, .cv-menu, button, input, textarea")) return;
    const rect = host.current.getBoundingClientRect();
    frameStart.current = { x: event.clientX, y: event.clientY };
    setFrameBox({ left: event.clientX - rect.left, top: event.clientY - rect.top, width: 0, height: 0 });
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const start = frameStart.current;
    if (!start || !host.current) return;
    const rect = host.current.getBoundingClientRect();
    setFrameBox({
      left: Math.min(start.x, event.clientX) - rect.left,
      top: Math.min(start.y, event.clientY) - rect.top,
      width: Math.abs(event.clientX - start.x),
      height: Math.abs(event.clientY - start.y),
    });
  };

  const finishFrame = (event: PointerEvent<HTMLDivElement>, create: boolean) => {
    const start = frameStart.current;
    if (!start) return;
    frameStart.current = null;
    setFrameBox(null);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    setTool("select");
    if (!create) return;
    const moved = Math.abs(event.clientX - start.x) >= 8 || Math.abs(event.clientY - start.y) >= 8;
    if (!moved) {
      ui.makeFrame(flow.screenToFlowPosition({ x: event.clientX, y: event.clientY }));
      return;
    }
    const p0 = flow.screenToFlowPosition({ x: Math.min(start.x, event.clientX), y: Math.min(start.y, event.clientY) });
    const p1 = flow.screenToFlowPosition({ x: Math.max(start.x, event.clientX), y: Math.max(start.y, event.clientY) });
    const w = Math.round(p1.x - p0.x), h = Math.round(p1.y - p0.y);
    if (w < 40 || h < 40) return;
    void ui.store.addNode({ kind: "frame", x: Math.round(p0.x), y: Math.round(p0.y), w, h, name: msg.canvas.newFrameName })
      .then((node) => { if (node) { ui.setEditing(node.id); ui.focusNode(node.id); } });
  };

  return (
    <div ref={host} className={`cv-flow${tool === "frame" ? " cv-framing" : ""}`} tabIndex={0} aria-label={msg.canvas.flowWrapperAria}
      onDragOver={(e) => { if (e.dataTransfer.types.includes(PAPER_DRAG)) e.preventDefault(); }} onDrop={onDrop}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={(e) => finishFrame(e, true)} onPointerCancel={(e) => finishFrame(e, false)}>
      <div className={`cv-flow-in${ui.chainMode && ui.chain ? " cv-dimming" : ""}${connectFrom || linking ? " cv-connecting" : ""}`}>
      <ReactFlow<CardNode, RelationLink>
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
        onNodeDragStart={onNodeDragStart} onNodeDrag={onNodeDrag} onNodeDragStop={onNodeDragStop}
        onConnect={onConnect} onConnectEnd={onConnectEnd} isValidConnection={isValidConnection}
        onNodeDoubleClick={(_, node) => (node.type === "note" ? ui.setEditing(node.id) : node.type === "frame" ? undefined : ui.peek(node.id))}
        onNodeClick={(_, node) => { if (connectFrom && connectFrom !== node.id && node.type !== "frame") { onConnect({ source: connectFrom, target: node.id, sourceHandle: null, targetHandle: null }); setConnectFrom(null); } }}
        onDoubleClick={onPaneDouble}
        connectionMode={ConnectionMode.Loose} connectionRadius={36}
        selectionOnDrag={tool === "select"} panOnDrag={tool === "hand" ? true : [1, 2]} selectionMode={SelectionMode.Partial}
        panOnScroll zoomOnScroll={false} zoomOnPinch zoomOnDoubleClick={false} zoomActivationKeyCode={["Meta", "Control"]}
        minZoom={0.15} maxZoom={2.5} fitView fitViewOptions={{ padding: "56px", maxZoom: 1 }}
        elevateNodesOnSelect={false} elevateEdgesOnSelect={false}
        deleteKeyCode={null} selectionKeyCode="Shift" multiSelectionKeyCode="Shift" disableKeyboardA11y
        proOptions={{ hideAttribution: true }} aria-label={msg.canvas.flowAria}
      >
        <ZoomClass host={host} />
        <Panel position="top-left"><ChecksPanel ui={ui} /></Panel>
        <Panel position="bottom-center"><ToolsPanel ui={ui} tool={tool} setTool={setTool} connectFrom={connectFrom} setConnectFrom={setConnectFrom} /></Panel>
        <Panel position="bottom-right"><ZoomPanel /></Panel>
        <MiniMap position="bottom-left" pannable zoomable nodeColor={miniColor} nodeBorderRadius={8} className="cv-minimap" ariaLabel={msg.canvas.minimapAria} />
      </ReactFlow>
      </div>
      {frameBox && <div className="cv-frame-draft" style={frameBox} />}
    </div>
  );
}
