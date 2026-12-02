import { useEffect, useRef, useState } from "react";
import { api, missingModel } from "../api";
import { costHint, waiting } from "../guidance";
import { useI18n } from "../i18n";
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
  const { msg } = useI18n();
  const [loaded] = useAsync((signal?: AbortSignal) => api.recall(cardId, signal), [cardId]);
  if (loaded.state === "error") return <div className="warnbox" role="alert">{loaded.message}</div>;
  if (loaded.state !== "ready") return <div className="tag">{msg.review.loadingFeedback}</div>;
  return <Saved initial={loaded.data} name={name} onChanged={onChanged} />;
}

export function RecallFeedback({ view, name, onChange, disabled }: {
  view: RecallView; name: string; onChange: (view: RecallView) => void; disabled: boolean;
}) {
  const { msg, ui } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requireModel = useModelSetup();
  const pollErrorRef = useRef(msg.review.pollRetryError);
  pollErrorRef.current = msg.review.pollRetryError;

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
        setError(pollErrorRef.current);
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
      else setError(cause instanceof Error ? cause.message : msg.review.evaluateFailed);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rs-feedback">
      {!view.evaluation && !waiting(view.evaluation_state) && (
        <div className="row">
          <button className="ghost" disabled={busy || disabled} onClick={() => void evaluate()}>{msg.review.checkForMeBtn}</button>
          <span className="tag">{view.evaluate_configured ? costHint(view.evaluate_estimated_usd, ui) : msg.review.configureEvalModel}</span>
        </div>
      )}
      {waiting(view.evaluation_state) && <div className="gen-wait"><Wait>{msg.review.evaluatingWait}</Wait></div>}
      {view.evaluation_state === "budget_exceeded" && <div className="warnbox">{msg.review.budgetExceeded}</div>}
      {view.evaluation_state === "failed" && <div className="warnbox">{msg.review.evalFailed}</div>}
      {error && <div className="warnbox" role="alert">{error}</div>}
      {view.evaluation && <AnswerEvaluation
        view={{ ...view, question_index: 0, revisions: view.card.revision }} kind={view.card.review_question.kind}
        names={{ [view.card.concept_id]: name }} paperId={view.card.paper_id}
        canExplain={view.card.review_question.form !== "recognize"}
        onJump={(quote) => navigate(paperPageLink(view.card.paper_id, quote.page))} />}
    </div>
  );
}
