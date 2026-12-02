import { useEffect, useId, useState } from "react";
import { api } from "../api";
import type { MetadataField, MetadataView } from "../guidance";
import { useI18n } from "../i18n";
import type { PaperView } from "../types";
import { Modal, useToast } from "../ui";

function Editor({ paper, initial, suggestedTitle, onClose, onSaved }: {
  paper: PaperView; initial: Record<MetadataField, string>; suggestedTitle: boolean; onClose: () => void; onSaved: () => void;
}) {
  const { msg } = useI18n();
  const toast = useToast();
  const id = useId();
  const [values, setValues] = useState(initial);
  const [saving, setSaving] = useState(false);
  const fields: [MetadataField, string, string][] = [
    ["title", msg.panel.metadata.titleLabel, ""],
    ["authors", msg.panel.metadata.authorsLabel, msg.panel.metadata.authorsHint],
    ["venue", msg.panel.metadata.venueLabel, ""],
    ["published_at", msg.panel.metadata.yearLabel, msg.panel.metadata.yearHint],
  ];
  const save = async () => {
    setSaving(true);
    try {
      // 只提交改过的字段：没动的来源元数据不被“钉”成用户修正，也不会因格式不合被拒
      const changed = Object.fromEntries(fields.map(([key]) => key).filter((key) => values[key].trim() !== initial[key].trim()).map((key) => [key, values[key].trim()]));
      if (Object.keys(changed).length > 0) await api.saveMetadata(paper.paper_id, changed);
      onSaved();
      onClose();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal title={msg.panel.metadata.modalTitle} onClose={onClose} width={480}>
      <p className="tag" style={{ marginTop: 0 }}>{msg.panel.metadata.modalLead}</p>
      {fields.map(([key, label, hint]) => (
        <div key={key} className="meta-field">
          <label htmlFor={`${id}-${key}`}>{label}</label>
          <input id={`${id}-${key}`} className="field" value={values[key]} placeholder={hint}
            aria-describedby={key === "title" && suggestedTitle ? `${id}-title-hint` : undefined}
            onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
          {key === "title" && suggestedTitle && <span id={`${id}-title-hint`} className="tag">{msg.panel.metadata.titleSuggestionHint}</span>}
        </div>
      ))}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary sm" onClick={() => void save()} disabled={saving}>{msg.common.save}</button>
      </div>
    </Modal>
  );
}

export function MetadataPrompt({ paper, onSaved, onlyWhenPending = false }: {
  paper: PaperView; onSaved: () => void; onlyWhenPending?: boolean;
}) {
  const { msg } = useI18n();
  const [view, setView] = useState<MetadataView | null>(null);
  const [editing, setEditing] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let alive = true;
    api.metadata(paper.paper_id).then((v) => alive && setView(v), () => undefined);
    return () => { alive = false; };
  }, [paper.paper_id, version]);
  const initial: Record<MetadataField, string> = {
    title: view?.corrected.title ?? view?.title_suggestion ?? paper.title,
    authors: view?.corrected.authors ?? paper.authors.join(msg.common.authorSeparator),
    venue: view?.corrected.venue ?? paper.venue ?? "",
    published_at: view?.corrected.published_at ?? paper.published_at ?? "",
  };
  const done = () => { setVersion((v) => v + 1); onSaved(); };
  const needsTitle = view?.pending && !view.corrected.title;
  if (onlyWhenPending && !needsTitle && !editing) return null;
  return (
    <>
      {needsTitle && onlyWhenPending && (
        <div className="reader-metadata" role="note">
          <span>{msg.panel.metadata.pendingBadge}</span>
          <button className="ghost sm" onClick={() => setEditing(true)}>{msg.panel.metadata.completeInfoBtn}</button>
        </div>
      )}
      {needsTitle && !onlyWhenPending && (
        <div className="meta-prompt" role="note">
          <div>{msg.panel.metadata.pendingBanner}</div>
          <div className="row" style={{ marginTop: 6 }}>
            <button className="primary sm" onClick={() => setEditing(true)}>{msg.panel.metadata.completeInfoBtn}</button>
            {view.title_suggestion && <span className="tag">{msg.panel.metadata.pendingTitleHint}</span>}
          </div>
        </div>
      )}
      {!needsTitle && !onlyWhenPending && (
        <button className="link-btn" onClick={() => setEditing(true)}>{msg.panel.metadata.editInfoBtn}</button>
      )}
      {editing && <Editor paper={paper} initial={initial} suggestedTitle={!!view?.title_suggestion && view.corrected.title == null}
        onClose={() => setEditing(false)} onSaved={done} />}
    </>
  );
}
