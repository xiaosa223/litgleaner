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
  const { msg } = useI18n();
  const width = selection.truncatedPages ? 450 : BAR_WIDTH;
  const left = Math.max(8, Math.min(selection.anchor.x - width / 2, window.innerWidth - width - 8));
  const top = Math.max(8, selection.anchor.top - 44);
  return (
    <div className="selbar" style={{ left, top }} role="toolbar" aria-label={msg.reader.selbarAria} onMouseDown={(e) => e.preventDefault()}>
      {selection.truncatedPages && (
        <span style={{ fontSize: 11, opacity: 0.72, padding: "0 6px" }} title={msg.reader.selPageOnlyTitle}>{msg.reader.selPageOnly}</span>
      )}
      <button onClick={() => onAction("translate")}>{msg.reader.selTranslate}</button>
      <button onClick={() => onAction("highlight")}>{msg.reader.selHighlight}</button>
      <button onClick={() => onAction("note")}>{msg.reader.selNote}</button>
      <button onClick={() => onAction("canvas")}>{msg.reader.clipToCanvas}</button>
      {canAsk && <button onClick={() => onAction("ask")}>{msg.reader.selAsk}</button>}
      <button className={autoHl ? "on" : ""} title={msg.reader.selAutoTitle} onClick={() => onAction("auto")}>{msg.reader.selAuto}</button>
    </div>
  );
}

export function NoteDialog({ target, onSave, onCancel }: { target: NoteTarget; onSave: (body: string) => void; onCancel: () => void }) {
  const { msg, t } = useI18n();
  const [body, setBody] = useState("");
  return (
    <Modal onClose={onCancel} width={520} title={target.quote ? msg.reader.noteDialogNewTitle : t(msg.reader.noteDialogBlockTitle, { n: (target.page ?? 0) + 1 })}>
      {target.quote && <AuthorQuote quote={target.quote} page={null} label={msg.reader.noteDialogOriginalBadge} />}
      <label className="lbl" htmlFor="noteBody"><span className="badge b-user">{msg.common.youBadge}</span>{msg.reader.noteDialogLabel}</label>
      <textarea id="noteBody" className="usernote" autoFocus value={body} onChange={(e) => setBody(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && body.trim()) onSave(body.trim()); }} />
      <div className="row">
        <button className="primary sm" disabled={!body.trim()} onClick={() => onSave(body.trim())}>{msg.common.save}</button>
        <button className="ghost" onClick={onCancel}>{msg.common.cancel}</button>
        <span className="tag">{t(msg.reader.noteDialogSaveHint, { mod: MOD })}</span>
      </div>
    </Modal>
  );
}
