import { useEffect, useId, useState } from "react";
import { api } from "../api";
import type { MetadataField, MetadataView } from "../guidance";
import type { PaperView } from "../types";
import { Modal, useToast } from "../ui";

const FIELDS: [MetadataField, string, string][] = [
  ["title", "标题", ""],
  ["authors", "作者", "用顿号或分号分隔"],
  ["venue", "期刊或会议", ""],
  ["published_at", "年份", "例如 2016"],
];

function Editor({ paper, initial, suggestedTitle, onClose, onSaved }: {
  paper: PaperView; initial: Record<MetadataField, string>; suggestedTitle: boolean; onClose: () => void; onSaved: () => void;
}) {
  const toast = useToast();
  const id = useId();
  const [values, setValues] = useState(initial);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      // 只提交改过的字段：没动的来源元数据不被“钉”成用户修正，也不会因格式不合被拒
      const changed = Object.fromEntries(FIELDS.map(([key]) => key).filter((key) => values[key].trim() !== initial[key].trim()).map((key) => [key, values[key].trim()]));
      if (Object.keys(changed).length > 0) await api.saveMetadata(paper.paper_id, changed);
      onSaved();
      onClose();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal title="补全论文信息" onClose={onClose} width={480}>
      <p className="tag" style={{ marginTop: 0 }}>只改你看到的显示，不会改动从学术数据库查到的原始信息；清空某一项就恢复原样。</p>
      {FIELDS.map(([key, label, hint]) => (
        <div key={key} className="meta-field">
          <label htmlFor={`${id}-${key}`}>{label}</label>
          <input id={`${id}-${key}`} className="field" value={values[key]} placeholder={hint}
            aria-describedby={key === "title" && suggestedTitle ? `${id}-title-hint` : undefined}
            onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
          {key === "title" && suggestedTitle && <span id={`${id}-title-hint`} className="tag">标题按首页文字预填，可能带有作者名，请核对。</span>}
        </div>
      ))}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="ghost" onClick={onClose}>取消</button>
        <button className="primary sm" onClick={() => void save()} disabled={saving}>保存</button>
      </div>
    </Modal>
  );
}

export function MetadataPrompt({ paper, onSaved, onlyWhenPending = false }: {
  paper: PaperView; onSaved: () => void; onlyWhenPending?: boolean;
}) {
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
    authors: view?.corrected.authors ?? paper.authors.join("、"),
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
          <span>书目信息待核对</span>
          <button className="ghost sm" onClick={() => setEditing(true)}>补全信息</button>
        </div>
      )}
      {needsTitle && !onlyWhenPending && (
        <div className="meta-prompt" role="note">
          <div>学术来源尚未确认这篇论文的书目信息，请核对标题和作者。</div>
          <div className="row" style={{ marginTop: 6 }}>
            <button className="primary sm" onClick={() => setEditing(true)}>补全信息</button>
            {view.title_suggestion && <span className="tag">已按首页文字预填，可能连着作者名，请删掉多余部分</span>}
          </div>
        </div>
      )}
      {!needsTitle && !onlyWhenPending && (
        <button className="link-btn" onClick={() => setEditing(true)}>编辑信息</button>
      )}
      {editing && <Editor paper={paper} initial={initial} suggestedTitle={!!view?.title_suggestion && view.corrected.title == null}
        onClose={() => setEditing(false)} onSaved={done} />}
    </>
  );
}
