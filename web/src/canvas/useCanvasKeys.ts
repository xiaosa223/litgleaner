import { useReactFlow } from "@xyflow/react";
import { useEffect, useRef } from "react";
import type { CanvasUi } from "./context";
import type { CanvasTool } from "./drag";
import { EDGE_TYPES } from "./graph";

interface Keys {
  ui: CanvasUi;
  selection: { nodes: string[]; edge: string | null };
  setTool: (tool: CanvasTool) => void;
  startConnect: (id: string) => void;
  closeAll: () => void;
  onHelp: () => void;
  onFrame: () => void;
}

const TEXT = "input, textarea, select, [contenteditable='true'], [role='dialog'], [role='menu'], .modal";
const NATIVE = new Set(["Enter", " ", "Tab", "Backspace", "Delete"]);

function readingOrder(ui: CanvasUi): string[] {
  return ui.view.nodes.filter((n) => n.kind !== "frame").sort((a, b) => a.y - b.y || a.x - b.x).map((n) => n.id);
}

function onCanvas(target: HTMLElement | null): boolean {
  return !target || target === document.body || (Boolean(target.closest(".cv-flow")) && !target.closest("button, a, [role='button']"));
}

export function useCanvasKeys(keys: Keys) {
  const flow = useReactFlow();
  const latest = useRef(keys);
  latest.current = keys;
  useEffect(() => {
    const center = () => {
      const rect = document.querySelector(".cv-main")?.getBoundingClientRect();
      return flow.screenToFlowPosition({ x: (rect?.left ?? 0) + (rect?.width ?? innerWidth) / 2, y: (rect?.top ?? 0) + (rect?.height ?? innerHeight) / 2 });
    };
    const onKey = (event: KeyboardEvent) => {
      const { ui, selection, setTool, startConnect, closeAll, onHelp, onFrame } = latest.current;
      const target = event.target as HTMLElement | null;
      if (target?.closest(TEXT)) return;
      if (NATIVE.has(event.key) && !onCanvas(target)) return;
      const meta = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      if (meta && key === "z") { event.preventDefault(); if (event.shiftKey) ui.store.redo(); else ui.store.undo(); return; }
      if (meta || event.altKey) return;
      if (event.key === "Escape") { closeAll(); return; }
      if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        if (selection.edge) void ui.store.removeEdge(selection.edge);
        else if (selection.nodes.length) void ui.store.removeNodes(selection.nodes);
        return;
      }
      if (selection.edge && /^[1-7]$/.test(event.key)) { void ui.store.patchEdge(selection.edge, { type: EDGE_TYPES[Number(event.key) - 1] }); return; }
      if (event.shiftKey && event.code === "Digit1") { void flow.fitView({ padding: "56px", duration: 200 }); return; }
      if (event.shiftKey && event.code === "Digit0") { void flow.zoomTo(1, { duration: 150 }); return; }
      if (event.key === "Tab") {
        const order = readingOrder(ui);
        if (!order.length) return;
        event.preventDefault();
        const at = order.indexOf(ui.single ?? "");
        ui.focusNode(order[(at + (event.shiftKey ? -1 : 1) + order.length) % order.length]);
        return;
      }
      if (event.key === "Enter" && ui.single) {
        event.preventDefault();
        const node = ui.view.nodes.find((n) => n.id === ui.single);
        if (node?.kind === "note" || node?.kind === "frame") ui.setEditing(node.id); else if (node) ui.peek(node.id);
        return;
      }
      if (event.key === "?") { onHelp(); return; }
      if (event.repeat) return;
      if (key === "n") { event.preventDefault(); const c = center(); ui.createNote({ x: c.x - 112, y: c.y - 24 }, undefined, true); return; }
      if (key === "f") {
        if (selection.nodes.some((id) => ui.view.nodes.find((n) => n.id === id)?.kind !== "frame")) onFrame();
        else setTool("frame");
        return;
      }
      if (key === "v") { setTool("select"); return; }
      if (key === "h") { setTool("hand"); return; }
      if (key === "l" && ui.single) { startConnect(ui.single); return; }
      if (key === "r" && ui.single) { ui.toggleChain(); return; }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [flow]);
}
