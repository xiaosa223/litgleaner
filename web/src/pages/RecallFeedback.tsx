import { useEffect, useState } from "react";
import { api, missingModel } from "../api";
import { costHint, waiting } from "../guidance";
import type { RecallView } from "../knowledgeBase";
import { useModelSetup } from "../ModelSetup";
import { paperPageLink } from "../pageLink";
import { AnswerEvaluation } from "../panel/AnswerCards";
import { navigate } from "../router";
import { Wait } from "../Wait";
import { useAsync } from "../useAsync";

function Saved({ initial, name, onChanged }: { initial: RecallView; name: string; onChanged: () => void }) {
  const [view, setView] = useState(initial);
  const change = (next: RecallView) => {
    setView(next);
    if (next.evaluation && !view.evaluation) onChanged();
  };
  return <RecallFeedback view={view} name={name} onChange={change} disabled={false} />;
}

export function SavedRecall({ cardId, name, onChanged }: { cardId: string; name: string; onChanged: () => void }) {
  const [loaded] = useAsync((signal?: AbortSignal) => api.recall(cardId, signal), [cardId]);
  if (loaded.state === "error") return <div className="warnbox" role="alert">{loaded.message}</div>;
  if (loaded.state !== "ready") return <div className="tag">正在读取回忆评价…</div>;
  return <Saved initial={loaded.data} name={name} onChanged={onChanged} />;
}

export function RecallFeedback({ view, name, onChange, disabled }: {
  view: RecallView; name: string; onChange: (view: RecallView) => void; disabled: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requireModel = useModelSetup();
  useEffect(() => {
    if (!waiting(view.evaluation_state)) return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const next = await api.recall(view.card.id, abort.signal);
        if (abort.signal.aborted) return;
        onChange(next);
        setError(null);
        if (waiting(next.evaluation_state)) timer = setTimeout(() => void load(), 1500);
      } catch {
        if (abort.signal.aborted) return;
        setError("评价暂时没取到，正在重试。回忆已保存，也可以先完成自评。");
        timer = setTimeout(() => void load(), 3000);
      }
    };
    timer = setTimeout(() => void load(), 1000);
    return () => { abort.abort(); clearTimeout(timer); };
  }, [view.card.id, view.evaluation_state, onChange]);

  const evaluate = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await api.evaluateRecall(view.card.id));
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "evaluate", () => void evaluate());
      else setError(cause instanceof Error ? cause.message : "没能开始评价，回忆已保存，请重试");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rs-feedback">
      {!view.evaluation && !waiting(view.evaluation_state) && (
        <div className="row">
          <button className="ghost" disabled={busy || disabled} onClick={() => void evaluate()}>帮我看看</button>
          <span className="tag">{view.evaluate_configured ? costHint(view.evaluate_estimated_usd) : "先配置回答评价模型"}</span>
        </div>
      )}
      {waiting(view.evaluation_state) && <div className="gen-wait"><Wait>正在对照原文看你的回忆…</Wait></div>}
      {view.evaluation_state === "budget_exceeded" && <div className="warnbox">今天的模型预算已用完，回忆已保存。可以先自评，明天再看评价。</div>}
      {view.evaluation_state === "failed" && <div className="warnbox">评价没有完成，回忆已保存，可以重试或先自评。</div>}
      {error && <div className="warnbox" role="alert">{error}</div>}
      {view.evaluation && <AnswerEvaluation
        view={{ ...view, question_index: 0, revisions: view.card.revision }} kind={view.card.review_question.kind}
        names={{ [view.card.concept_id]: name }} paperId={view.card.paper_id}
        canExplain={view.card.review_question.form !== "recognize"}
        onJump={(quote) => navigate(paperPageLink(view.card.paper_id, quote.page))} />}
    </div>
  );
}
