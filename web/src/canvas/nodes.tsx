import { Handle, NodeResizer, NodeToolbar, Position, type Node, type NodeProps } from "@xyflow/react";
import { BookOpen, CircleAlert, CircleCheck, CircleDashed, CircleHelp, Eye, FileText, Flag, Lightbulb, PenLine, Quote, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useCanvasUi } from "./context";
import { NOTE_TAGS, TAG_LABEL, paperName } from "./graph";
import type { CanvasNode, NoteTag } from "./types";

export type CardData = { node: CanvasNode };
export type CardNode = Node<CardData>;

const TAG_ICON: Record<NoteTag, typeof Lightbulb> = { idea: Lightbulb, question: CircleHelp, gap: CircleDashed, conclusion: Flag };
const SIDES = [Position.Top, Position.Right, Position.Bottom, Position.Left];

function Handles() {
  return <>{SIDES.map((side) => <Handle key={side} id={side} type="source" position={side} className="cv-handle" />)}</>;
}

function Bar({ id, children }: { id: string; children: ReactNode }) {
  const ui = useCanvasUi();
  return (
    <NodeToolbar nodeId={id} isVisible={ui.single === id && ui.editing !== id} position={Position.Top} offset={12}>
      <div className="cv-bar nodrag nopan" role="toolbar" aria-label="卡片操作">{children}</div>
    </NodeToolbar>
  );
}

function ChainButton() {
  const ui = useCanvasUi();
  return <button className="cv-b" aria-pressed={ui.chainMode} onClick={ui.toggleChain} title="只看这张卡片的推理链（R）"><Eye size={14} aria-hidden />推理链</button>;
}

function DeleteButton({ id, title }: { id: string; title: string }) {
  const ui = useCanvasUi();
  return <button className="cv-b" onClick={() => void ui.store.removeNodes([id])} title={title} aria-label={title}><Trash2 size={14} aria-hidden /></button>;
}

function venueLine(venue: string | null, year: string | null): string {
  const v = (venue ?? "").replace(/International Conference on|Proceedings of|IEEE/g, "").replace(/\(.*?\)/g, "").replace(/\s+/g, " ").trim();
  return [year, v].filter(Boolean).join(" · ");
}

export function PaperCard({ id, data }: NodeProps<CardNode>) {
  const ui = useCanvasUi();
  const node = data.node;
  const paper = node.paper_id ? ui.papers.get(node.paper_id) : undefined;
  const [naming, setNaming] = useState(false);
  return (
    <div className="cv-card cv-paper">
      <Bar id={id}>
        <button className="cv-b" onClick={() => ui.peek(id)}><BookOpen size={14} aria-hidden />看这篇<kbd>↵</kbd></button>
        {naming
          ? <input className="cv-input" autoFocus defaultValue={node.label ?? ""} placeholder="短名，例如 PIWich" maxLength={40}
              onBlur={(e) => { setNaming(false); void ui.store.patchNode(id, { label: e.target.value.trim() || null }); }}
              onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") e.currentTarget.value = node.label ?? ""; if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }} />
          : <button className="cv-b" onClick={() => setNaming(true)}><PenLine size={14} aria-hidden />短名</button>}
        <ChainButton />
        <span className="cv-sep" />
        <DeleteButton id={id} title="从画布移走（论文仍在文库里）" />
      </Bar>
      <div className="cv-head"><FileText size={14} aria-hidden className="cv-faint" />
        {node.label ? <span className="cv-name">{node.label}</span> : <span className="cv-kind">论文</span>}
        <span className={`cv-rs ${paper?.reading_status ?? ""}`} title={paper?.reading_status === "read" ? "已读" : paper?.reading_status === "reading" ? "在读" : "未读"} /></div>
      {paper && <div className={node.label ? "cv-title" : "cv-title cv-title-main"}>{paper.title}</div>}
      {paper && <div className="cv-meta">{venueLine(paper.venue, paper.year)}</div>}
      <Handles />
    </div>
  );
}

export function ExcerptCard({ id, data }: NodeProps<CardNode>) {
  const ui = useCanvasUi();
  const node = data.node;
  const where = node.page !== null ? `p.${node.page + 1}` : "摘要";
  return (
    <div className="cv-card cv-excerpt">
      <Bar id={id}>
        <button className="cv-b" onClick={() => ui.peek(id)}><BookOpen size={14} aria-hidden />看原文<kbd>↵</kbd></button>
        <ChainButton />
        <span className="cv-sep" />
        <DeleteButton id={id} title="删除摘句" />
      </Bar>
      <blockquote className="cv-quote">“{node.quote}”</blockquote>
      <button className="cv-src nodrag" onClick={() => ui.peek(id)}><Quote size={12} aria-hidden />{paperName({ label: null, paper_id: node.paper_id }, ui.papers)} · {where}</button>
      <Handles />
    </div>
  );
}

function NoteEditor({ node }: { node: CanvasNode }) {
  const ui = useCanvasUi();
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    let frame = 0;
    let tries = 0;
    const grab = () => {
      const area = ref.current;
      if (!area) return;
      area.focus();
      if (document.activeElement === area) { area.setSelectionRange(area.value.length, area.value.length); return; }
      if (++tries < 20) frame = requestAnimationFrame(grab);
    };
    grab();
    return () => cancelAnimationFrame(frame);
  }, []);
  const fit = (area: HTMLTextAreaElement) => { area.style.height = "auto"; area.style.height = area.scrollHeight + "px"; };
  const cancelled = useRef(false);
  const finish = (value: string) => {
    ui.setEditing(null);
    const text = cancelled.current ? (node.text ?? "").trim() : value.trim();
    if (!text && ui.fresh === node.id) void ui.store.discardNode(node.id);
    else if (!cancelled.current) void ui.store.patchNode(node.id, { text });
  };
  return (
    <textarea ref={ref} className="cv-text cv-editing nodrag nowheel nopan" defaultValue={node.text ?? ""} rows={2} aria-label="想法"
      placeholder="写下你的想法……" onInput={(e) => fit(e.currentTarget)} onFocus={(e) => fit(e.currentTarget)}
      onBlur={(e) => finish(e.target.value)}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Escape") cancelled.current = true;
        if ((e.key === "Enter" && !e.shiftKey) || e.key === "Escape") { e.preventDefault(); e.currentTarget.blur(); }
      }} />
  );
}

export function NoteCard({ id, data }: NodeProps<CardNode>) {
  const ui = useCanvasUi();
  const node = data.node;
  const tag = node.tag ?? "idea";
  const Icon = TAG_ICON[tag];
  const ungrounded = ui.view.checks.ungrounded_conclusions.includes(id);
  return (
    <div className={`cv-card cv-note tag-${tag}`}>
      <Bar id={id}>
        {NOTE_TAGS.map((t) => { const TagIcon = TAG_ICON[t]; return <button key={t} className="cv-b" aria-pressed={tag === t} onClick={() => void ui.store.patchNode(id, { tag: t })}><TagIcon size={14} aria-hidden />{TAG_LABEL[t]}</button>; })}
        <span className="cv-sep" />
        {tag === "question" && <button className="cv-b" aria-pressed={node.resolved} onClick={() => void ui.store.patchNode(id, { resolved: !node.resolved })}><CircleCheck size={14} aria-hidden />已回答</button>}
        {tag === "conclusion" && <button className="cv-b" onClick={() => ui.askChange(id)}>改主意的条件</button>}
        <button className="cv-b" onClick={() => ui.setEditing(id)} title="编辑（↵）" aria-label="编辑"><PenLine size={14} aria-hidden /></button>
        <ChainButton />
        <DeleteButton id={id} title="删除想法" />
      </Bar>
      <div className="cv-tag"><Icon size={12} aria-hidden />{TAG_LABEL[tag]}
        {tag === "conclusion" && node.decided_at && <span className="cv-faint">· {Number(node.decided_at.slice(5, 7))}/{Number(node.decided_at.slice(8, 10))}</span>}
        {tag === "question" && node.resolved && <span className="cv-ok">· 已回答</span>}</div>
      {ui.editing === id ? <NoteEditor node={node} /> : <div className="cv-text">{node.text?.trim() || <span className="cv-faint">空白的想法</span>}</div>}
      {tag === "conclusion" && <div className="cv-change"><b>什么会让我改主意</b>{node.change_mind || <span className="cv-faint">还没写</span>}</div>}
      {ungrounded && <div className="cv-warn"><CircleAlert size={12} aria-hidden />还没有落到原文上</div>}
      <Handles />
    </div>
  );
}

export function FrameCard({ id, data, selected }: NodeProps<CardNode>) {
  const ui = useCanvasUi();
  const node = data.node;
  const done = (value: string) => { ui.setEditing(null); const name = value.trim(); if (name) void ui.store.patchNode(id, { name }); };
  return (
    <div className="cv-frame">
      <NodeResizer isVisible={selected && ui.single === id} minWidth={160} minHeight={100} lineClassName="cv-resize-line" handleClassName="cv-resize-handle"
        onResizeEnd={(_, p) => void ui.store.moveNodes([{ id, x: node.x, y: node.y, w: node.w ?? p.width, h: node.h ?? p.height }], [{ id, x: Math.round(p.x), y: Math.round(p.y), w: Math.round(p.width), h: Math.round(p.height) }])} />
      <Bar id={id}>
        <button className="cv-b" onClick={() => ui.setEditing(id)}><PenLine size={14} aria-hidden />改名</button>
        <span className="cv-sep" />
        <DeleteButton id={id} title="只删区域，卡片保留" />
      </Bar>
      {ui.editing === id
        ? <input className="cv-fname cv-input nodrag" autoFocus onFocus={(e) => e.currentTarget.select()} defaultValue={node.name ?? ""} maxLength={60} aria-label="区域名称"
            onBlur={(e) => done(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") e.currentTarget.value = node.name ?? ""; if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }} />
        : <div className="cv-fname" onDoubleClick={() => ui.setEditing(id)}>{node.name}</div>}
    </div>
  );
}

export const nodeTypes = { paper: PaperCard, excerpt: ExcerptCard, note: NoteCard, frame: FrameCard };
