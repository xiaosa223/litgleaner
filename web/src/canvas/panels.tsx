import { Popover } from "@base-ui/react/popover";
import { useReactFlow, useViewport } from "@xyflow/react";
import { CircleCheck, Eye, Frame, GitBranch, Hand, Maximize, MousePointer2, Spline, StickyNote, ZoomIn, ZoomOut } from "lucide-react";
import type { CanvasUi } from "./context";
import type { CanvasTool } from "./drag";
import { nodeText } from "./graph";
import { useI18n } from "../i18n";

type CheckKey = "ungrounded_conclusions" | "unanswered_rebuttals" | "open_questions" | "lonely_notes";
const CHECKS: { key: CheckKey; warn: boolean; text: (n: number) => string; tip: string }[] = [
  { key: "ungrounded_conclusions", warn: true, text: (n) => `${n} 个结论没落到原文`, tip: "顺着支持、导致、前提、举例、相关往回找，找不到任何论文或摘句" },
  { key: "unanswered_rebuttals", warn: true, text: (n) => `${n} 处反驳待回应`, tip: "回应后在连线上点“已回应”" },
  { key: "open_questions", warn: false, text: (n) => `${n} 个疑问未回答`, tip: "回答后在卡片上点“已回答”" },
  { key: "lonely_notes", warn: false, text: (n) => `${n} 个想法没连线`, tip: "还没有和任何卡片连起来" },
];

function CheckChip({ ui, item }: { ui: CanvasUi; item: (typeof CHECKS)[number] }) {
  const ids = ui.view.checks[item.key];
  const nameOf = (id: string): string => {
    if (item.key === "unanswered_rebuttals") {
      const edge = ui.view.edges.find((e) => e.id === id);
      const node = (nid: string | undefined) => ui.view.nodes.find((n) => n.id === nid);
      const a = node(edge?.source_id), b = node(edge?.target_id);
      return a && b ? `${nodeText(a, ui.papers).slice(0, 18)} 反驳 ${nodeText(b, ui.papers).slice(0, 18)}` : "反驳";
    }
    const node = ui.view.nodes.find((n) => n.id === id);
    return node ? nodeText(node, ui.papers).slice(0, 40) : id;
  };
  const go = (id: string) => (item.key === "unanswered_rebuttals" ? ui.selectEdge(id) : ui.focusNode(id));
  return (
    <Popover.Root>
      <Popover.Trigger className={`cv-chk${item.warn ? " warn" : ""}`}>{item.text(ids.length)}</Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="bottom" align="start" sideOffset={6} collisionPadding={8}>
          <Popover.Popup className="cv-menu" aria-label={item.text(ids.length)}>
            <div className="cv-menu-tip">{item.tip}</div>
            {ids.map((id) => <button key={id} className="cv-mi" onClick={() => go(id)}>{nameOf(id)}</button>)}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function ChecksPanel({ ui }: { ui: CanvasUi }) {
  const conclusions = ui.view.nodes.some((n) => n.kind === "note" && n.tag === "conclusion");
  const grounded = ui.view.checks.ungrounded_conclusions.length === 0;
  return (
    <div className="cv-float cv-checks" role="status" aria-label="推理检查">
      <span className="cv-checks-title"><GitBranch size={14} aria-hidden />推理检查</span>
      {conclusions && grounded && <span className="cv-chk ok"><CircleCheck size={12} aria-hidden />结论都落到了原文</span>}
      {!conclusions && <span className="cv-chk ok">还没有结论</span>}
      {CHECKS.filter((item) => ui.view.checks[item.key].length > 0).map((item) => <CheckChip key={item.key} ui={ui} item={item} />)}
    </div>
  );
}

export function ToolsPanel({ ui, tool, setTool, connectFrom, setConnectFrom }: {
  ui: CanvasUi; tool: CanvasTool; setTool: (t: CanvasTool) => void; connectFrom: string | null; setConnectFrom: (id: string | null) => void;
}) {
  const { msg } = useI18n();
  const flow = useReactFlow();
  const center = () => { const rect = document.querySelector(".cv-flow")?.getBoundingClientRect(); return flow.screenToFlowPosition({ x: (rect?.left ?? 0) + (rect?.width ?? 0) / 2, y: (rect?.top ?? 0) + (rect?.height ?? 0) / 2 }); };
  return (
    <div className="cv-float cv-tools" role="toolbar" aria-label={msg.canvas.toolSelect}>
      <button className="cv-tool" aria-pressed={tool === "select"} onClick={() => setTool("select")} title={`${msg.canvas.toolSelect} (V)`} aria-label={msg.canvas.toolSelect}><MousePointer2 size={16} /></button>
      <button className="cv-tool" aria-pressed={tool === "hand"} onClick={() => setTool("hand")} title="平移：拖空白处移动画布（H）" aria-label="平移"><Hand size={16} /></button>
      <span className="cv-sep" />
      <button className="cv-tool" onClick={() => { const c = center(); ui.createNote({ x: c.x - 112, y: c.y - 24 }, undefined, true); }} title="写一个想法（N）" aria-label="写一个想法"><StickyNote size={16} /></button>
      <button className="cv-tool" aria-pressed={tool === "frame"} onClick={() => {
        if (flow.getNodes().some((n) => n.selected && n.type !== "frame")) ui.makeFrame(center());
        else setTool(tool === "frame" ? "select" : "frame");
      }} title={`${msg.canvas.toolFrame} (F)`} aria-label={msg.canvas.toolFrame}><Frame size={16} /></button>
      <button className="cv-tool" aria-pressed={Boolean(connectFrom)} disabled={!ui.single || ui.view.nodes.find((n) => n.id === ui.single)?.kind === "frame"} onClick={() => setConnectFrom(connectFrom ? null : ui.single)} title="从选中的卡片连线，再点另一张（L）" aria-label="连线"><Spline size={16} /></button>
      <span className="cv-sep" />
      <button className="cv-tool" aria-pressed={ui.chainMode} disabled={!ui.single} onClick={ui.toggleChain} title="只看选中卡片的推理链（R）" aria-label="推理链"><Eye size={16} /></button>
    </div>
  );
}

export function ZoomPanel() {
  const flow = useReactFlow();
  const { zoom } = useViewport();
  return (
    <div className="cv-float cv-zoom">
      <button className="cv-tool" onClick={() => void flow.zoomOut({ duration: 150 })} aria-label="缩小"><ZoomOut size={16} /></button>
      <button className="cv-pct" onClick={() => void flow.zoomTo(1, { duration: 150 })} title="100%（⇧0）">{Math.round(zoom * 100)}%</button>
      <button className="cv-tool" onClick={() => void flow.zoomIn({ duration: 150 })} aria-label="放大"><ZoomIn size={16} /></button>
      <button className="cv-tool" onClick={() => void flow.fitView({ padding: "56px", duration: 200 })} title="看全部（⇧1）" aria-label="看全部"><Maximize size={16} /></button>
    </div>
  );
}
