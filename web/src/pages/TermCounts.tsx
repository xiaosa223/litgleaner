// 检索词命中篇数：按编辑表里还没保存的词，向来源查近一年的篇数（第 7.2 节）。不调用模型，每行一次检索请求。
import { useState } from "react";
import { topicApi } from "../api";
import { useI18n } from "../i18n";
import { countBody, countFor, hitsText, rowKey, tooLong, type TermHits } from "../termCounts";
import type { Editor } from "../topicQuery";
import { Wait } from "../Wait";

const excludeKey = (editor: Editor) => editor.exclude.map((t) => t.trim().toLowerCase()).filter(Boolean).sort().join("|");

export function useTermCounts(topicId: string) {
  const { msg } = useI18n();
  const q = msg.topicQuery;
  const [counted, setCounted] = useState<{ rows: Map<string, TermHits>; exclude: string; source: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (editor: Editor) => {
    const body = countBody(editor);
    if (!body) { setError(q.countNoTerm); return; }
    if (tooLong(editor)) { setError(q.countTooLong); return; }
    setBusy(true); setError(null);
    try {
      const result = await topicApi.termCounts(topicId, body);
      const rows = editor.include.filter((row) => row.term.trim());
      setCounted({ rows: new Map(rows.map((row, i) => [rowKey(row), result.counts[i]])), exclude: excludeKey(editor), source: result.source });
    } catch (cause) {
      const countErrors = q.countErrors as Record<string, string>;
      setError(cause instanceof Error ? countErrors[cause.message] ?? cause.message : q.countFailed);
    } finally { setBusy(false); }
  };
  /** 改了这一行或排除词之后，旧篇数不再对应，返回 null */
  const hitsFor = (editor: Editor, row: Editor["include"][number]) =>
    counted && counted.exclude === excludeKey(editor) ? countFor(counted.rows, row) : null;
  return { run, busy, error, hitsFor, source: counted?.source ?? null };
}

export type TermCountState = ReturnType<typeof useTermCounts>;

export function Hits({ item }: { item: TermHits | null }) {
  const { ui, msg } = useI18n();
  return item ? <div className="why"><span className="badge">{msg.topicQuery.hitsBadge}</span> {hitsText(item, ui)}</div> : null;
}

export function CountButton({ state, editor }: { state: TermCountState; editor: Editor }) {
  const { ui, msg, t } = useI18n();
  const q = msg.topicQuery;
  const source = state.source ? (ui === "en" ? state.source : ` ${state.source} `) : q.fallbackSource;
  return (
    <div className="query-count">
      <button className="ghost sm" disabled={state.busy} onClick={() => void state.run(editor)}>
        {state.busy ? <Wait inButton>{q.countingBtn}</Wait> : q.countTermsBtn}
      </button>
      <span className="tag">{t(q.countTermsHint, { source })}</span>
      {state.error && <div className="hint-line bad" role="alert">{state.error}</div>}
    </div>
  );
}
