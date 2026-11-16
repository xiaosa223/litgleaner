// 概念关系与疑似重复（第 12.7 节）：模型在生成导读时提议并附理由，你确认或删除；不影响掌握程度。
import { useState } from "react";
import { api } from "../api";
import { relationLabel, type MergeView, type RelatedView } from "../guidance";
import { mergeSourceLabel } from "../knowledgeBase";
import { useToast } from "../ui";
import { useAsync } from "../useAsync";

function useDecide(onDone: () => void) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const decide = async (target: string, decision: "confirmed" | "rejected") => {
    setBusy(target);
    try {
      await api.decideConcept(target, decision);
      onDone();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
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
  const { busy, decide } = useDecide(onChanged);
  if (related.length === 0 && merged.length === 0) return null;
  return (
    <>
      {merged.length > 0 && (
        <div className="tag" style={{ marginTop: 6 }}>
          也叫：{merged.map((m) => (
            <span key={m.merge_id} className="alias">
              {m.name}
              <button className="link-btn" disabled={busy === m.merge_id} title="不是同一个概念，拆开"
                onClick={() => void decide(m.merge_id, "rejected")}>拆开</button>
            </span>
          ))}
        </div>
      )}
      {related.length > 0 && (
        <>
          <div className="lbl">相关概念</div>
          <ul className="related">
            {related.map((item) => (
              <li key={item.link_id} className={item.confirmed ? "" : "proposed"}>
                <span className="rk">{relationLabel(item)}</span>
                <button className="link-btn" onClick={() => onSelect(item.concept_id)}>{item.name}</button>
                {!item.confirmed && <span className="badge b-model">模型提议</span>}
                <div className="tag">{item.reason}</div>
                {!item.confirmed && (
                  <div className="row" style={{ marginTop: 2 }}>
                    <button className="ghost" disabled={busy === item.link_id} onClick={() => void decide(item.link_id, "confirmed")}>对</button>
                    <button className="ghost" disabled={busy === item.link_id} onClick={() => void decide(item.link_id, "rejected")}>删除</button>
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
  const [loaded, reload] = useAsync(() => api.pendingMerges(), [version]);
  if (loaded.state !== "ready" || loaded.data.length === 0) return null;
  return <MergeList merges={loaded.data} title="这几组可能是同一个概念" onChanged={() => { reload(); onChanged(); }} />;
}

export function MergeList({ merges, title, onChanged }: { merges: MergeView[]; title: string; onChanged: () => void }) {
  const { busy, decide } = useDecide(onChanged);
  return (
    <div className="merge-box" role="region" aria-label={title}>
      <b>{title}</b>
      {merges.map((m) => (
        <div className="merge-row" key={m.merge_id}>
          <div>
            “{m.from_name}” 和 “{m.into_name}”
            <span className={`badge ${m.source === "rule" ? "b-rule" : "b-model"}`}>{mergeSourceLabel(m.source)}</span>
            <div className="tag">{m.reason}</div>
          </div>
          <div className="row" style={{ marginTop: 0 }}>
            <button className="primary sm" disabled={busy === m.merge_id} onClick={() => void decide(m.merge_id, "confirmed")}>合并</button>
            <button className="ghost" disabled={busy === m.merge_id} onClick={() => void decide(m.merge_id, "rejected")}>不是</button>
          </div>
        </div>
      ))}
      <div className="tag">合并后按一个概念记掌握程度和回答；原来的记录都保留。</div>
    </div>
  );
}
