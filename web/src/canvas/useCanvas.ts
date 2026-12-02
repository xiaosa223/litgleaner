import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { canvasApi } from "../api";
import { useI18n } from "../i18n";
import { DIRECTED, freeSpot } from "./graph";
import { diffPatch, emptyHistory, record, stepBack, stepForward, type Command, type History } from "./history";
import type { CanvasChange, CanvasEdge, CanvasNode, CanvasView, EdgeCreate, EdgePatch, LayoutItem, NodeCreate, NodePatch } from "./types";

export type CanvasLoad = { state: "loading" } | { state: "error"; message: string } | { state: "ready"; view: CanvasView };
type Geometry = Pick<CanvasNode, "x" | "y" | "w" | "h">;

function merge(view: CanvasView, change: CanvasChange, removedNode: string | null, pending: ReadonlyMap<string, Geometry>): CanvasView {
  const removed = new Set(change.removed_edge_ids);
  let nodes = removedNode ? view.nodes.filter((n) => n.id !== removedNode) : view.nodes;
  if (change.node) {
    const held = pending.get(change.node.id);
    const node = held ? { ...change.node, ...held } : change.node;
    nodes = nodes.some((n) => n.id === node.id) ? nodes.map((n) => (n.id === node.id ? node : n)) : [...nodes, node];
  }
  let edges = view.edges.filter((e) => !removed.has(e.id));
  if (change.edge) {
    const edge = change.edge;
    edges = edges.some((e) => e.id === edge.id) ? edges.map((e) => (e.id === edge.id ? edge : e)) : [...edges, edge];
  }
  return { ...view, nodes, edges, checks: change.checks };
}

function applyLayout(view: CanvasView, items: readonly LayoutItem[]): CanvasView {
  const byId = new Map(items.map((item) => [item.id, item]));
  return { ...view, nodes: view.nodes.map((n) => { const item = byId.get(n.id); return item ? { ...n, x: item.x, y: item.y, w: item.w ?? n.w, h: item.h ?? n.h } : n; }) };
}

function sameLink(edge: CanvasEdge, body: EdgeCreate): boolean {
  if (edge.source_id === body.source_id && edge.target_id === body.target_id) return true;
  const undirected = !DIRECTED.has(edge.type) || !DIRECTED.has(body.type);
  return undirected && edge.source_id === body.target_id && edge.target_id === body.source_id;
}

function restores(command: Command): boolean {
  return command.kind === "node-restore" || command.kind === "edge-restore" || (command.kind === "batch" && command.steps.some(restores));
}

export function useCanvas(canvasId: string, onError: (message: string) => void) {
  const { msg, t } = useI18n();
  const [load, setLoad] = useState<CanvasLoad>({ state: "loading" });
  const [history, setHistoryState] = useState<History>(emptyHistory);
  const historyRef = useRef<History>(emptyHistory);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const viewRef = useRef<CanvasView | null>(null);
  const pendingLayout = useRef(new Map<string, Geometry>());
  const errorRef = useRef(onError);
  errorRef.current = onError;
  const canvasMsgRef = useRef(msg.canvas);
  canvasMsgRef.current = msg.canvas;
  const formatRef = useRef(t);
  formatRef.current = t;

  const setHistory = useCallback((update: (h: History) => History) => {
    historyRef.current = update(historyRef.current);
    setHistoryState(historyRef.current);
  }, []);

  const setView = useCallback((update: (view: CanvasView) => CanvasView) => {
    if (!viewRef.current) return;
    viewRef.current = update(viewRef.current);
    setLoad({ state: "ready", view: viewRef.current });
  }, []);

  const reload = useCallback(async () => {
    try {
      const view = await canvasApi.view(canvasId);
      viewRef.current = view;
      setLoad({ state: "ready", view });
    } catch (error) {
      const message = error instanceof Error ? error.message : canvasMsgRef.current.openFailed;
      if (viewRef.current) errorRef.current(formatRef.current(canvasMsgRef.current.refreshFailed, { message }));
      else setLoad({ state: "error", message });
    }
  }, [canvasId]);

  useEffect(() => { void reload(); }, [reload]);

  const enqueue = useCallback(<T,>(task: () => Promise<T>): Promise<T | null> => {
    const next = queue.current.then(task).catch(async (error: unknown) => {
      errorRef.current(error instanceof Error ? error.message : canvasMsgRef.current.saveFailed);
      await reload();
      return null;
    });
    queue.current = next;
    return next;
  }, [reload]);

  const apply = useCallback((change: CanvasChange, removedNode: string | null = null) => setView((v) => merge(v, change, removedNode, pendingLayout.current)), [setView]);
  const remember = useCallback((command: Command) => setHistory((h) => record(h, command)), [setHistory]);

  const execute = useCallback(async (command: Command): Promise<void> => {
    switch (command.kind) {
      case "node-restore": await canvasApi.restoreNode(command.id); return;
      case "node-delete": apply(await canvasApi.removeNode(command.id), command.id); return;
      case "node-patch": apply(await canvasApi.patchNode(command.id, command.after)); return;
      case "layout": await canvasApi.layout(canvasId, command.after); setView((v) => applyLayout(v, command.after)); return;
      case "edge-restore": await canvasApi.restoreEdge(command.id); return;
      case "edge-delete": apply(await canvasApi.removeEdge(command.id)); return;
      case "edge-patch": apply(await canvasApi.patchEdge(command.id, command.after)); return;
      case "batch": for (const step of command.steps) await execute(step); return;
    }
  }, [apply, canvasId, setView]);

  const replay = useCallback((pick: (h: History) => { history: History; run: Command } | null) => enqueue(async () => {
    const step = pick(historyRef.current);
    if (!step) return;
    await execute(step.run);
    setHistory(() => step.history);
    if (restores(step.run)) await reload();
  }), [enqueue, execute, reload, setHistory]);

  const linkTo = useCallback(async (body: EdgeCreate): Promise<CanvasEdge | null> => {
    const view = viewRef.current;
    const ends = [body.source_id, body.target_id].map((id) => view?.nodes.find((n) => n.id === id));
    if (body.source_id === body.target_id || ends.some((n) => !n || n.kind === "frame")) return null;
    const existing = view?.edges.find((e) => sameLink(e, body));
    if (existing) return existing;
    const change = await canvasApi.addEdge(canvasId, body);
    apply(change);
    return change.edge;
  }, [apply, canvasId]);

  return useMemo(() => ({
    load,
    canUndo: history.done.length > 0,
    canRedo: history.undone.length > 0,
    undo: () => void replay(stepBack),
    redo: () => void replay(stepForward),
    reload,
    addNode: (body: NodeCreate, link?: { from: string; type: EdgeCreate["type"] }, avoid = false) => enqueue(async () => {
      const current = viewRef.current;
      const already = body.kind === "paper" ? current?.nodes.find((n) => n.kind === "paper" && n.paper_id === body.paper_id) : undefined;
      if (already) return already;
      const spot = avoid ? freeSpot(current?.nodes ?? [], { x: body.x, y: body.y }) : { x: body.x, y: body.y };
      const change = await canvasApi.addNode(canvasId, { ...body, x: Math.round(spot.x), y: Math.round(spot.y) });
      const created = change.node as CanvasNode;
      apply(change);
      if (created.paper_id && !viewRef.current?.papers.some((p) => p.paper_id === created.paper_id)) await reload();
      if (!link) { remember({ kind: "node-restore", id: created.id }); return created; }
      try {
        const edge = await linkTo({ source_id: link.from, target_id: created.id, type: link.type });
        remember(edge ? { kind: "batch", steps: [{ kind: "node-restore", id: created.id }, { kind: "edge-restore", id: edge.id }] } : { kind: "node-restore", id: created.id });
        return created;
      } catch (error) {
        apply(await canvasApi.removeNode(created.id), created.id);
        throw error;
      }
    }),
    patchNode: (id: string, patch: NodePatch) => enqueue(async () => {
      const current = viewRef.current?.nodes.find((n) => n.id === id);
      const diff = current ? diffPatch<NodePatch>(current as NodePatch, patch) : null;
      if (!diff) return null;
      const change = await canvasApi.patchNode(id, diff.after);
      apply(change);
      remember({ kind: "node-patch", id, before: diff.before, after: diff.after });
      return change.node;
    }),
    discardNode: (id: string) => enqueue(async () => {
      apply(await canvasApi.removeNode(id), id);
      const created = (c: Command): boolean => (c.kind === "node-restore" && c.id === id) || (c.kind === "batch" && c.steps.some(created));
      setHistory((h) => ({ ...h, done: h.done.filter((c) => !created(c)) }));
    }),
    removeNodes: (ids: string[]) => enqueue(async () => {
      const done: Command[] = [];
      try {
        for (const id of ids) {
          if (!viewRef.current?.nodes.some((n) => n.id === id)) continue;
          apply(await canvasApi.removeNode(id), id);
          done.push({ kind: "node-delete", id });
        }
      } finally {
        if (done.length) remember(done.length === 1 ? done[0] : { kind: "batch", steps: done });
      }
    }),
    moveNodes: (before: LayoutItem[], after: LayoutItem[]) => {
      if (!after.length) return Promise.resolve(null);
      for (const item of after) pendingLayout.current.set(item.id, { x: item.x, y: item.y, w: item.w ?? null, h: item.h ?? null });
      setView((v) => applyLayout(v, after));
      return enqueue(async () => {
        try {
          await canvasApi.layout(canvasId, after);
          remember({ kind: "layout", before, after });
        } finally {
          for (const item of after) pendingLayout.current.delete(item.id);
        }
      });
    },
    addEdge: (body: EdgeCreate) => enqueue(async () => {
      const known = viewRef.current?.edges.some((e) => sameLink(e, body));
      const edge = await linkTo(body);
      if (edge && !known) remember({ kind: "edge-restore", id: edge.id });
      return edge;
    }),
    patchEdge: (id: string, patch: EdgePatch) => enqueue(async () => {
      const current = viewRef.current?.edges.find((e) => e.id === id);
      if (!current) return;
      const diff = patch.flip ? { before: { flip: true }, after: { flip: true } } : diffPatch<EdgePatch>(current as EdgePatch, patch);
      if (!diff) return;
      apply(await canvasApi.patchEdge(id, diff.after));
      remember({ kind: "edge-patch", id, before: diff.before, after: diff.after });
    }),
    removeEdge: (id: string) => enqueue(async () => {
      if (!viewRef.current?.edges.some((e) => e.id === id)) return;
      apply(await canvasApi.removeEdge(id));
      remember({ kind: "edge-delete", id });
    }),
    rename: (question: string) => enqueue(async () => {
      const canvas = await canvasApi.update(canvasId, { question });
      setView((v) => ({ ...v, canvas }));
    }),
  }), [load, history, replay, reload, enqueue, canvasId, apply, remember, linkTo, setHistory, setView]);
}

export type CanvasStore = ReturnType<typeof useCanvas>;
