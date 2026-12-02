// 概念关系与疑似重复（第 12.7 节）：模型在生成导读时提议并附理由，你确认或删除；不影响掌握程度。
import { useState } from "react";
import { api } from "../api";
import { relationLabel, type MergeView, type RelatedView } from "../guidance";
import { useI18n } from "../i18n";
import { mergeSourceLabel } from "../knowledgeBase";
import { useToast } from "../ui";
import { useAsync } from "../useAsync";

function useDecide(onDone: () => void) {
  const { msg } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const decide = async (target: string, decision: "confirmed" | "rejected") => {
    setBusy(target);
    try {
      await api.decideConcept(target, decision);
      onDone();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    } finally {
      setBusy(null);
    }
  };
  return { busy, decide };
}

export function Related({ related, merged, onSelect, onChanged }: {
  related: RelatedView[]; merged: { merge_id: string; name: string }[];
  onSelect: (conceptId: string) => void; onChanged: () => void;
}) {
  const { msg, ui } = useI18n();
  const { busy, decide } = useDecide(onChanged);
  if (related.length === 0 && merged.length === 0) return null;
  return (
    <>
      {merged.length > 0 && (
        <div className="tag" style={{ marginTop: 6 }}>
          {msg.knowledge.alsoCalled}{merged.map((m) => (
            <span key={m.merge_id} className="alias">
              {m.name}
              <button className="link-btn" disabled={busy === m.merge_id} title={msg.knowledge.splitTitle}
                onClick={() => void decide(m.merge_id, "rejected")}>{msg.knowledge.splitBtn}</button>
            </span>
          ))}
        </div>
      )}
      {related.length > 0 && (
        <>
          <div className="lbl">{msg.knowledge.relatedTitle}</div>
          <ul className="related">
            {related.map((item) => (
              <li key={item.link_id} className={item.confirmed ? "" : "proposed"}>
                <span className="rk">{relationLabel(item, ui)}</span>
                <button className="link-btn" onClick={() => onSelect(item.concept_id)}>{item.name}</button>
                {!item.confirmed && <span className="badge b-model">{msg.knowledge.mergeSourceModel}</span>}
                <div className="tag">{item.reason}</div>
                {!item.confirmed && (
                  <div className="row" style={{ marginTop: 2 }}>
                    <button className="ghost" disabled={busy === item.link_id} onClick={() => void decide(item.link_id, "confirmed")}>{msg.knowledge.confirmBtn}</button>
                    <button className="ghost" disabled={busy === item.link_id} onClick={() => void decide(item.link_id, "rejected")}>{msg.common.delete}</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export function MergeSuggestions({ version, onChanged }: { version: number; onChanged: () => void }) {
  const { msg } = useI18n();
  const [loaded, reload] = useAsync(() => api.pendingMerges(), [version]);
  if (loaded.state !== "ready" || loaded.data.length === 0) return null;
  return <MergeList merges={loaded.data} title={msg.knowledge.pendingMergesTitle} onChanged={() => { reload(); onChanged(); }} />;
}

export function MergeList({ merges, title, onChanged }: { merges: MergeView[]; title: string; onChanged: () => void }) {
  const { msg, t, ui } = useI18n();
  const { busy, decide } = useDecide(onChanged);
  return (
    <div className="merge-box" role="region" aria-label={title}>
      <b>{title}</b>
      {merges.map((m) => (
        <div className="merge-row" key={m.merge_id}>
          <div>
            {t(msg.knowledge.mergePair, { from: m.from_name, into: m.into_name })}
            <span className={`badge ${m.source === "rule" ? "b-rule" : "b-model"}`}>{mergeSourceLabel(m.source, ui)}</span>
            <div className="tag">{m.reason}</div>
          </div>
          <div className="row" style={{ marginTop: 0 }}>
            <button className="primary sm" disabled={busy === m.merge_id} onClick={() => void decide(m.merge_id, "confirmed")}>{msg.knowledge.mergeBtn}</button>
            <button className="ghost" disabled={busy === m.merge_id} onClick={() => void decide(m.merge_id, "rejected")}>{msg.knowledge.notSameBtn}</button>
          </div>
        </div>
      ))}
      <div className="tag">{msg.knowledge.mergeHint}</div>
    </div>
  );
}
