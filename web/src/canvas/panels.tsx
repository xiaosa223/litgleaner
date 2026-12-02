import { Popover } from "@base-ui/react/popover";
import { useReactFlow, useViewport } from "@xyflow/react";
import { CircleCheck, Eye, Frame, GitBranch, Hand, Maximize, MousePointer2, Spline, StickyNote, ZoomIn, ZoomOut } from "lucide-react";
import { useI18n } from "../i18n";
import type { CanvasUi } from "./context";
import type { CanvasTool } from "./drag";
import { nodeText } from "./graph";

type CheckKey = "ungrounded_conclusions" | "unanswered_rebuttals" | "open_questions" | "lonely_notes";

interface CheckEntry {
  key: CheckKey;
  warn: boolean;
  label: string;
  tip: string;
}

function CheckChip({ ui, item }: { ui: CanvasUi; item: CheckEntry }) {
  const { msg, t, ui: uiLang } = useI18n();
  const ids = ui.view.checks[item.key];
  const nameOf = (id: string): string => {
    if (item.key === "unanswered_rebuttals") {
      const edge = ui.view.edges.find((e) => e.id === id);
      const node = (nid: string | undefined) => ui.view.nodes.find((n) => n.id === nid);
      const a = node(edge?.source_id), b = node(edge?.target_id);
      return a && b
        ? t(msg.canvas.checks.rebutPair, { a: nodeText(a, ui.papers, uiLang).slice(0, 18), b: nodeText(b, ui.papers, uiLang).slice(0, 18) })
        : msg.canvas.checks.rebutFallback;
    }
    const node = ui.view.nodes.find((n) => n.id === id);
    return node ? nodeText(node, ui.papers, uiLang).slice(0, 40) : id;
  };
  const go = (id: string) => (item.key === "unanswered_rebuttals" ? ui.selectEdge(id) : ui.focusNode(id));
  return (
    <Popover.Root>
      <Popover.Trigger className={`cv-chk${item.warn ? " warn" : ""}`}>{item.label}</Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="bottom" align="start" sideOffset={6} collisionPadding={8}>
          <Popover.Popup className="cv-menu" aria-label={item.label}>
            <div className="cv-menu-tip">{item.tip}</div>
            {ids.map((id) => <button key={id} className="cv-mi" onClick={() => go(id)}>{nameOf(id)}</button>)}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function ChecksPanel({ ui }: { ui: CanvasUi }) {
  const { msg, t } = useI18n();
  const c = msg.canvas.checks;
  const conclusions = ui.view.nodes.some((n) => n.kind === "note" && n.tag === "conclusion");
  const grounded = ui.view.checks.ungrounded_conclusions.length === 0;
  const items: CheckEntry[] = [
    { key: "ungrounded_conclusions", warn: true, label: t(c.ungroundedText, { n: ui.view.checks.ungrounded_conclusions.length }), tip: c.ungroundedTip },
    { key: "unanswered_rebuttals", warn: true, label: t(c.rebuttalsText, { n: ui.view.checks.unanswered_rebuttals.length }), tip: c.rebuttalsTip },
    { key: "open_questions", warn: false, label: t(c.questionsText, { n: ui.view.checks.open_questions.length }), tip: c.questionsTip },
    { key: "lonely_notes", warn: false, label: t(c.lonelyText, { n: ui.view.checks.lonely_notes.length }), tip: c.lonelyTip },
  ];
  return (
    <div className="cv-float cv-checks" role="status" aria-label={c.checksAria}>
      <span className="cv-checks-title"><GitBranch size={14} aria-hidden />{c.checksTitle}</span>
      {conclusions && grounded && <span className="cv-chk ok"><CircleCheck size={12} aria-hidden />{c.allGrounded}</span>}
      {!conclusions && <span className="cv-chk ok">{c.noConclusions}</span>}
      {items.filter((item) => ui.view.checks[item.key].length > 0).map((item) => <CheckChip key={item.key} ui={ui} item={item} />)}
    </div>
  );
}

export function ToolsPanel({ ui, tool, setTool, connectFrom, setConnectFrom }: {
  ui: CanvasUi; tool: CanvasTool; setTool: (t: CanvasTool) => void; connectFrom: string | null; setConnectFrom: (id: string | null) => void;
}) {
  const { msg } = useI18n();
  const flow = useReactFlow();
  const center = () => { const rect = document.querySelector(".cv-flow")?.getBoundingClientRect(); return flow.screenToFlowPosition({ x: (rect?.left ?? 0) + (rect?.width ?? 0) / 2, y: (rect?.top ?? 0) + (rect?.height ?? 0) / 2 }); };
  const tl = msg.canvas.tools;
  return (
    <div className="cv-float cv-tools" role="toolbar" aria-label={msg.canvas.toolSelect}>
      <button className="cv-tool" aria-pressed={tool === "select"} onClick={() => setTool("select")} title={`${msg.canvas.toolSelect} (V)`} aria-label={msg.canvas.toolSelect}><MousePointer2 size={16} /></button>
      <button className="cv-tool" aria-pressed={tool === "hand"} onClick={() => setTool("hand")} title={tl.handTitle} aria-label={tl.handAria}><Hand size={16} /></button>
      <span className="cv-sep" />
      <button className="cv-tool" onClick={() => { const c = center(); ui.createNote({ x: c.x - 112, y: c.y - 24 }, undefined, true); }} title={tl.noteTitle} aria-label={tl.noteAria}><StickyNote size={16} /></button>
      <button className="cv-tool" aria-pressed={tool === "frame"} onClick={() => {
        if (flow.getNodes().some((n) => n.selected && n.type !== "frame")) ui.makeFrame(center());
        else setTool(tool === "frame" ? "select" : "frame");
      }} title={`${msg.canvas.toolFrame} (F)`} aria-label={msg.canvas.toolFrame}><Frame size={16} /></button>
      <button className="cv-tool" aria-pressed={Boolean(connectFrom)} disabled={!ui.single || ui.view.nodes.find((n) => n.id === ui.single)?.kind === "frame"} onClick={() => setConnectFrom(connectFrom ? null : ui.single)} title={tl.connectTitle} aria-label={tl.connectAria}><Spline size={16} /></button>
      <span className="cv-sep" />
      <button className="cv-tool" aria-pressed={ui.chainMode} disabled={!ui.single} onClick={ui.toggleChain} title={tl.chainTitle} aria-label={tl.chainAria}><Eye size={16} /></button>
    </div>
  );
}

export function ZoomPanel() {
  const { msg } = useI18n();
  const flow = useReactFlow();
  const { zoom } = useViewport();
  const z = msg.canvas.zoom;
  return (
    <div className="cv-float cv-zoom">
      <button className="cv-tool" onClick={() => void flow.zoomOut({ duration: 150 })} aria-label={z.zoomOutAria}><ZoomOut size={16} /></button>
      <button className="cv-pct" onClick={() => void flow.zoomTo(1, { duration: 150 })} title={z.zoom100Title}>{Math.round(zoom * 100)}%</button>
      <button className="cv-tool" onClick={() => void flow.zoomIn({ duration: 150 })} aria-label={z.zoomInAria}><ZoomIn size={16} /></button>
      <button className="cv-tool" onClick={() => void flow.fitView({ padding: "56px", duration: 200 })} title={z.fitAllTitle} aria-label={z.fitAllAria}><Maximize size={16} /></button>
    </div>
  );
}
