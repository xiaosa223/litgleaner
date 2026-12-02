// 笔记：高亮的原文和你写的笔记，可检索、能跳回原文。
import { ArrowUpRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { Annotation } from "../types";
import { AuthorQuote, UserText, useToast } from "../ui";

function Note({ item, onChange, onJump }: { item: Annotation; onChange: () => void; onJump: () => void }) {
  const { msg, t } = useI18n();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.body ?? "");
  const run = async (action: () => Promise<void>, done: string) => {
    try {
      await action();
      toast(done);
      onChange();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.actionFailed);
    }
  };
  return (
    <li>
      {item.quote ? (
        <AuthorQuote quote={item.quote} page={item.page} onJump={onJump} label={null} />
      ) : (
        <div className="tag">
          {item.page !== null ? (
            <>{t(msg.common.pageNumber, { n: item.page + 1 })} <span className="link" onClick={onJump}>{msg.panel.notesTab.jumpBtn}<ArrowUpRight size={12} aria-hidden /></span></>
          ) : msg.panel.notesTab.wholeNoteLabel}
        </div>
      )}
      {editing ? (
        <>
          <label className="tag" htmlFor={`edit-${item.id}`}>{msg.panel.notesTab.noteLabel}</label>
          <textarea id={`edit-${item.id}`} className="usernote" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <div className="edit-row">
            <button className="primary sm" onClick={() => void run(async () => { await api.editAnnotation(item.id, draft.trim() || null); setEditing(false); }, msg.panel.notesTab.savedToast)}>{msg.common.save}</button>
            <button className="ghost" onClick={() => setEditing(false)}>{msg.common.cancel}</button>
          </div>
        </>
      ) : (
        item.body && <UserText text={item.body} />
      )}
      {!editing && (
        <div className="annot-actions">
          <button className="ghost" onClick={() => setEditing(true)}>{item.body ? msg.common.edit : msg.panel.notesTab.writeNoteBtn}</button>
          <button className="ghost" onClick={() => void run(() => api.removeAnnotation(item.id), msg.panel.notesTab.deletedToast)}>{msg.common.delete}</button>
        </div>
      )}
    </li>
  );
}

export function NotesTab({ paperId, annotations, onChange, onJump }: {
  paperId: string; annotations: Annotation[]; onChange: () => void; onJump: (a: Annotation) => void;
}) {
  const { msg } = useI18n();
  const toast = useToast();
  const [filter, setFilter] = useState("");
  const [draft, setDraft] = useState("");
  const q = filter.toLowerCase();
  const list = annotations.filter((a) => !q || `${a.quote ?? ""}${a.body ?? ""}`.toLowerCase().includes(q));
  const add = async () => {
    try {
      await api.addAnnotation(paperId, { kind: "note", body: draft.trim() });
      setDraft("");
      toast(msg.reader.notedToast);
      onChange();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.saveRetry);
    }
  };
  return (
    <>
      <label className="sr-only" htmlFor="noteSearch">{msg.panel.notesTab.searchLabel}</label>
      <input id="noteSearch" className="search" placeholder={msg.panel.notesTab.searchPlaceholder} value={filter} onChange={(e) => setFilter(e.target.value)} />
      {list.length ? (
        <ul className="list">{[...list].reverse().map((a) => <Note key={a.id} item={a} onChange={onChange} onJump={() => onJump(a)} />)}</ul>
      ) : (
        <div className="tag">{filter ? msg.panel.notesTab.noMatchingNotes : msg.panel.notesTab.emptyNotesHint}</div>
      )}
      <div className="sec" style={{ marginTop: 16 }}>
        <div className="lbl"><span className="badge b-user">{msg.common.youBadge}</span>{msg.panel.notesTab.wholeNoteLabel}</div>
        <textarea className="usernote" aria-label={msg.panel.notesTab.wholeNoteLabel} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={msg.panel.notesTab.wholeNotePlaceholder} />
        <div className="row"><button className="primary sm" disabled={!draft.trim()} onClick={() => void add()}>{msg.panel.notesTab.addNoteBtn}</button></div>
      </div>
    </>
  );
}
