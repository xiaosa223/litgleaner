import "@xyflow/react/dist/base.css";
import "./canvas.css";
import { ReactFlowProvider, useReactFlow } from "@xyflow/react";
import { ArrowLeft, Keyboard, Library, ListTree, MessagesSquare, Redo2, RotateCw, Undo2, Workflow } from "lucide-react";
import { useCallback, useMemo, useRef, useState } from "react";
import { ChatView } from "../chat/ChatView";
import { LIBRARY, useLibraryChat } from "../chat/LibraryAssistant";
import { useThreads } from "../chat/useThreads";
import { useI18n } from "../i18n";
import { paperPageLink } from "../pageLink";
import { useMedia } from "../prefs";
import type { QaScope } from "../qa";
import { goBack, navigate, paths } from "../router";
import { Modal, useToast } from "../ui";
import { useColumn } from "../useColumn";
import { Wait } from "../Wait";
import { CanvasFlow } from "./CanvasFlow";
import { CanvasContext, type CanvasUi } from "./context";
import type { CanvasTool } from "./drag";
import { chainOf, incident } from "./graph";
import { Outline } from "./Outline";
import { Peek } from "./Peek";
import { Shelf } from "./Shelf";
import { useCanvasKeys } from "./useCanvasKeys";
import { useCanvas, type CanvasStore } from "./useCanvas";
import type { CanvasView } from "./types";

const KEYS: [string, string][] = [
  ["写一个想法", "双击空白 · N"], ["连线", "从卡片边上的圆点拖出；拖到空白处新建想法"], ["改关系类型", "选中连线后 1–7"],
  ["只看推理链", "R"], ["框选 / 平移", "拖空白处 · 空格 + 拖"], ["缩放", "⌘ + 滚轮 · 双指捏合"], ["编辑想法 / 看论文", "↵"],
  ["删除", "⌫"], ["撤销 / 重做", "⌘Z · ⇧⌘Z"], ["看全部 / 100%", "⇧1 · ⇧0"], ["在卡片间移动", "Tab"], ["区域", "F"],
];

function ChangeMind({ store, view, nodeId, onClose }: { store: CanvasStore; view: CanvasView; nodeId: string; onClose: () => void }) {
  const node = view.nodes.find((n) => n.id === nodeId);
  const [text, setText] = useState(node?.change_mind ?? "");
  return (
    <Modal title="什么会让我改主意" onClose={onClose} width={520}>
      <p className="tag" style={{ marginTop: -4 }}>写具体：出现什么证据，你会推翻这个结论。</p>
      <textarea className="field cv-user-field" autoFocus value={text} onChange={(e) => setText(e.target.value)} rows={4} maxLength={1000} aria-label="改主意的条件" />
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>取消</button>
        <button className="primary" onClick={() => { void store.patchNode(nodeId, { change_mind: text.trim() || null }); onClose(); }}>保存</button>
      </div>
    </Modal>
  );
}

function CanvasAssistant({ canvasId }: { canvasId: string }) {
  const { msg } = useI18n();
  const [chatScope, setChatScope] = useState<"canvas" | "library">("canvas");
  const canvasScope: QaScope = useMemo(() => ({ scope: "canvas", canvasId }), [canvasId]);
  const canvasThreads = useThreads(canvasScope);
  const libraryChat = useLibraryChat();
  const scope = chatScope === "canvas" ? canvasScope : LIBRARY;
  const threads = chatScope === "canvas" ? canvasThreads : libraryChat.threads;
  const scopeSwitch = (
    <div className="seg" role="group" aria-label={msg.nav.assistant}>
      <button type="button" aria-pressed={chatScope === "canvas"} onClick={() => setChatScope("canvas")}>{msg.canvas.scopeCanvas}</button>
      <button type="button" aria-pressed={chatScope === "library"} onClick={() => setChatScope("library")}>{msg.canvas.scopeLibrary}</button>
    </div>
  );
  return (
    <aside className="cv-assistant" aria-label={msg.nav.assistant}>
      <ChatView
        scope={scope}
        threads={threads}
        quote={null}
        onClearQuote={null}
        onJump={(citation) => navigate(paperPageLink(citation.paper_id, citation.page))}
        showThreads
        scopeSwitch={scopeSwitch}
        composer={chatScope === "library" ? { draft: libraryChat.draft, setDraft: libraryChat.setDraft } : undefined}
      />
    </aside>
  );
}

function Workspace({ store, view }: { store: CanvasStore; view: CanvasView }) {
  const toast = useToast();
  const flow = useReactFlow();
  const [shelf, setShelf] = useState(() => window.matchMedia("(min-width: 900px)").matches);
  const wide = useMedia("(min-width: 1100px)");
  const assistant = useColumn("canvas:assistant", { docked: wide, autoOpen: false, yielding: false });
  const [mode, setMode] = useState<"canvas" | "outline">("canvas");
  const [tool, setTool] = useState<CanvasTool>("select");
  const [editing, setEditing] = useState<string | null>(null);
  const [fresh, setFresh] = useState<string | null>(null);
  const [peek, setPeek] = useState<string | null>(null);
  const [changeFor, setChangeFor] = useState<string | null>(null);
  const [help, setHelp] = useState(false);
  const [chainMode, setChainMode] = useState(false);
  const [connectFrom, setConnectFrom] = useState<string | null>(null);
  const [selection, setSelection] = useState<{ nodes: string[]; edge: string | null }>({ nodes: [], edge: null });
  const pending = useRef<{ kind: "edge" | "node"; id: string } | null>(null);
  const [tick, setTick] = useState(0);
  const papers = useMemo(() => new Map(view.papers.map((p) => [p.paper_id, p])), [view.papers]);
  const single = selection.nodes.length === 1 && !selection.edge ? selection.nodes[0] : null;
  const chain = single ? (chainMode ? chainOf(single, view.edges) : incident(single, view.edges)) : null;

  const select = (kind: "edge" | "node", id: string) => { pending.current = { kind, id }; setTick((t) => t + 1); };
  const middle = () => {
    const rect = document.querySelector(".cv-main")?.getBoundingClientRect();
    return flow.screenToFlowPosition({ x: (rect?.left ?? 0) + (rect?.width ?? innerWidth) / 2, y: (rect?.top ?? 0) + (rect?.height ?? innerHeight) / 2 });
  };
  const createNote = (at: { x: number; y: number }, linkFrom?: string, avoid = false) => {
    void store.addNode({ kind: "note", x: Math.round(at.x), y: Math.round(at.y), text: "", tag: "idea" }, linkFrom ? { from: linkFrom, type: "related" } : undefined, avoid)
      .then((node) => { if (node) { setFresh(node.id); setEditing(node.id); select("node", node.id); } });
  };
  const makeFrame = (center: { x: number; y: number }) => {
    const chosen = flow.getNodes().filter((n) => n.selected && n.type !== "frame");
    const box = chosen.length ? flow.getNodesBounds(chosen) : { x: center.x - 240, y: center.y - 160, width: 480, height: 320 };
    void store.addNode({ kind: "frame", x: Math.round(box.x - 30), y: Math.round(box.y - 36), w: Math.round(box.width + 60), h: Math.round(box.height + 66), name: "新区域" })
      .then((node) => { if (node) { setEditing(node.id); select("node", node.id); } });
  };
  const placeExcerpt = (paperId: string, quote: string) => {
    const host = view.nodes.find((n) => n.kind === "paper" && n.paper_id === paperId);
    const count = view.nodes.filter((n) => n.kind === "excerpt" && n.paper_id === paperId).length;
    const at = host ? { x: host.x + 270, y: host.y + 24 * count } : middle();
    void store.addNode({ kind: "excerpt", paper_id: paperId, quote, excerpt_source: "abstract", x: Math.round(at.x), y: Math.round(at.y) }, undefined, true)
      .then((node) => { if (node) { toast("摘到画布了"); select("node", node.id); } });
  };
  const addPaper = (paperId: string, at?: { x: number; y: number }) => {
    const there = view.nodes.find((n) => n.kind === "paper" && n.paper_id === paperId);
    if (there) { select("node", there.id); return; }
    const spot = at ?? (() => { const c = middle(); return { x: c.x - 116, y: c.y - 40 }; })();
    void store.addNode({ kind: "paper", paper_id: paperId, x: Math.round(spot.x), y: Math.round(spot.y) }, undefined, !at).then((node) => { if (node) select("node", node.id); });
  };

  const ui: CanvasUi = {
    store, view, papers, editing,
    setEditing: (id) => { setEditing(id); if (id === null) setFresh(null); },
    fresh, chain, chainMode, toggleChain: () => setChainMode((v) => !v), single, selectedEdge: selection.edge, reasons: true,
    peek: (id) => setPeek(id), selectEdge: (id) => select("edge", id),
    focusNode: (id) => { setMode("canvas"); select("node", id); },
    createNote, makeFrame, askChange: (id) => setChangeFor(id), toast,
  };

  const startConnect = (id: string) => {
    if (view.nodes.find((n) => n.id === id)?.kind === "frame") return;
    setConnectFrom(id);
    toast("点另一张卡片，连到它");
  };
  useCanvasKeys({ ui, selection, setTool, startConnect, closeAll: () => { setPeek(null); setConnectFrom(null); setChainMode(false); setTool("select"); }, onHelp: () => setHelp(true), onFrame: () => makeFrame(middle()) });
  const onSelection = useCallback((nodes: string[], edge: string | null) => {
    setSelection((prev) => (prev.edge === edge && prev.nodes.join() === nodes.join() ? prev : { nodes, edge }));
  }, []);
  const onCanvas = useMemo(() => new Set(view.nodes.filter((n) => n.kind === "paper" && n.paper_id).map((n) => n.paper_id as string)), [view.nodes]);
  const { msg, ui: uiLang } = useI18n();

  return (
    <CanvasContext.Provider value={ui}>
      <div className="cv-app">
        <header className="cv-top">
          <button className="cv-iconbtn" onClick={() => goBack(paths.topic(view.canvas.topic_id) + "#desk")} aria-label={msg.reader.backToList}><ArrowLeft size={16} /></button>
          <button className="cv-iconbtn" aria-pressed={shelf} onClick={() => setShelf((v) => !v)} aria-label={uiLang === "en" ? "Shelf" : "论文架"}><Library size={16} /></button>
          <input className="cv-question" defaultValue={view.canvas.question} maxLength={300} aria-label={uiLang === "en" ? "Canvas Question" : "要想清楚的问题"}
            onBlur={(e) => { const q = e.target.value.trim(); if (q && q !== view.canvas.question) void store.rename(q); }}
            onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
          <div className="seg cv-seg" role="group" aria-label={uiLang === "en" ? "View" : "视图"}>
            <button aria-pressed={mode === "canvas"} onClick={() => setMode("canvas")} aria-label={uiLang === "en" ? "Canvas" : "画布"}><Workflow size={14} aria-hidden /><span className="cv-seg-l">{uiLang === "en" ? "Canvas" : "画布"}</span></button>
            <button aria-pressed={mode === "outline"} onClick={() => setMode("outline")} aria-label={uiLang === "en" ? "Outline" : "大纲"}><ListTree size={14} aria-hidden /><span className="cv-seg-l">{uiLang === "en" ? "Outline" : "大纲"}</span></button>
          </div>
          <button className="cv-iconbtn" onClick={store.undo} disabled={!store.canUndo} aria-label="撤销" title="撤销（⌘Z）"><Undo2 size={16} /></button>
          <button className="cv-iconbtn" onClick={store.redo} disabled={!store.canRedo} aria-label="重做" title="重做（⇧⌘Z）"><Redo2 size={16} /></button>
          <button className="cv-iconbtn" aria-pressed={assistant.open} onClick={assistant.toggle} aria-label={msg.canvas.assistant} title={msg.nav.assistant}><MessagesSquare size={16} /></button>
          <button className="cv-iconbtn" onClick={() => setHelp(true)} aria-label="快捷键与图例"><Keyboard size={16} /></button>
        </header>
        <div className={`cv-stage${shelf ? "" : " shelf-off"}${assistant.open ? " has-assistant" : ""}`}>
          {shelf && <Shelf topicId={view.canvas.topic_id} onCanvas={onCanvas} onAdd={(id) => addPaper(id)} onFind={(id) => addPaper(id)} />}
          <main className="cv-main">
            {mode === "canvas"
              ? <CanvasFlow ui={ui} tool={tool} setTool={setTool} connectFrom={connectFrom} setConnectFrom={setConnectFrom} pending={pending} tick={tick}
                  onSelection={onSelection} onCreateNote={createNote} onDropPaper={(id, at) => addPaper(id, at)} />
              : <Outline go={(id) => ui.focusNode(id)} />}
            {peek && <Peek nodeId={peek} onClose={() => setPeek(null)} onExcerpt={placeExcerpt} />}
          </main>
          {assistant.open && <CanvasAssistant canvasId={view.canvas.id} />}
        </div>
      </div>
      {changeFor && <ChangeMind store={store} view={view} nodeId={changeFor} onClose={() => setChangeFor(null)} />}
      {help && (
        <Modal title="快捷键与图例" onClose={() => setHelp(false)} width={560}>
          <div className="cv-keys">{KEYS.map(([what, key]) => <div key={what}><span>{what}</span><kbd>{key}</kbd></div>)}</div>
          <p className="tag">七种关系：支持、反驳、导致、前提、举例有方向；对比、相关没有方向。推理检查只按连线结构提示，不评价推理对不对，也不调用模型。</p>
        </Modal>
      )}
    </CanvasContext.Provider>
  );
}

export function CanvasPage({ canvasId }: { canvasId: string }) {
  const { msg } = useI18n();
  const toast = useToast();
  const store = useCanvas(canvasId, toast);
  if (store.load.state === "loading") return <div className="cv-app"><div className="view-msg"><Wait block>正在打开画布…</Wait></div></div>;
  if (store.load.state === "error") {
    return (
      <div className="cv-app"><div className="view-msg cv-fail" role="alert">
        <p>{store.load.message}</p>
        <div className="dialog-actions">
          <button className="ghost" onClick={() => goBack(paths.topics)}><ArrowLeft size={14} aria-hidden />{msg.common.back}</button>
          <button className="primary" onClick={() => void store.reload()}><RotateCw size={14} aria-hidden />{msg.common.retry}</button>
        </div>
      </div></div>
    );
  }
  return <ReactFlowProvider><Workspace store={store} view={store.load.view} /></ReactFlowProvider>;
}
