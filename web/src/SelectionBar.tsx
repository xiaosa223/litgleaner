// 选中文字后的深色工具条（翻译 / 高亮 / 记笔记 / 问 / 连续高亮），和记笔记的对话框。
import { useState } from "react";
import { useI18n } from "./i18n";
import type { TextSelection } from "./selection";
import type { Block, Rect } from "./types";
import { MOD } from "./platform";
import { AuthorQuote, Modal } from "./ui";

export interface NoteTarget {
  quote: string | null;
  page: number | null;
  block: Block | null;
  rects: Rect[];
}

const BAR_WIDTH = 390;

export function SelectionBar({ selection, autoHl, canAsk, onAction }: {
  selection: TextSelection; autoHl: boolean; canAsk: boolean; onAction: (action: "translate" | "highlight" | "note" | "canvas" | "ask" | "auto") => void;
}) {
  const { ui, msg } = useI18n();
  const width = selection.truncatedPages ? 450 : BAR_WIDTH;
  const left = Math.max(8, Math.min(selection.anchor.x - width / 2, window.innerWidth - width - 8));
  const top = Math.max(8, selection.anchor.top - 44);
  return (
    <div className="selbar" style={{ left, top }} role="toolbar" aria-label={ui === "en" ? "Selected text" : "选中文字"} onMouseDown={(e) => e.preventDefault()}>
      {selection.truncatedPages && (
        <span style={{ fontSize: 11, opacity: 0.72, padding: "0 6px" }} title="跨页选区只保留起始页文字，以保证页码与高亮坐标准确">{ui === "en" ? "Page only" : "仅本页"}</span>
      )}
      <button onClick={() => onAction("translate")}>{ui === "en" ? "Translate" : "翻译"}</button>
      <button onClick={() => onAction("highlight")}>{ui === "en" ? "Highlight" : "高亮"}</button>
      <button onClick={() => onAction("note")}>{ui === "en" ? "Note" : "记笔记"}</button>
      <button onClick={() => onAction("canvas")}>{msg.reader.clipToCanvas}</button>
      {canAsk && <button onClick={() => onAction("ask")}>{ui === "en" ? "Ask" : "问"}</button>}
      <button className={autoHl ? "on" : ""} title={ui === "en" ? "Highlight on every selection" : "之后每次选中都直接高亮，不再弹出菜单"} onClick={() => onAction("auto")}>{ui === "en" ? "Auto Highlight" : "连续高亮"}</button>
    </div>
  );
}

export function NoteDialog({ target, onSave, onCancel }: { target: NoteTarget; onSave: (body: string) => void; onCancel: () => void }) {
  const [body, setBody] = useState("");
  return (
    <Modal onClose={onCancel} width={520} title={target.quote ? "记笔记" : `给第 ${(target.page ?? 0) + 1} 页这段记一条笔记`}>
      {target.quote && <AuthorQuote quote={target.quote} page={null} label="原文" />}
      <label className="lbl" htmlFor="noteBody"><span className="badge b-user">你</span>笔记</label>
      <textarea id="noteBody" className="usernote" autoFocus value={body} onChange={(e) => setBody(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && body.trim()) onSave(body.trim()); }} />
      <div className="row">
        <button className="primary sm" disabled={!body.trim()} onClick={() => onSave(body.trim())}>保存</button>
        <button className="ghost" onClick={onCancel}>取消</button>
        <span className="tag">{MOD} + Enter 保存</span>
      </div>
    </Modal>
  );
}
