// 回答卡片：先写后看。用户写一到三句话，提交后才显示评价和参考答案（第 12.7 节）。
import { useState } from "react";
import { api } from "../api";
import {
  costHint, lengthHint, overallLabel, provenLevel, questionKindHint, questionKindLabel, verdictLabel, waiting,
  type CardView, type GuideQuestion,
} from "../guidance";
import { useI18n } from "../i18n";
import type { useGuide } from "../useGuide";
import { AuthorQuote, UserText, useToast } from "../ui";
import { SourcedText, type JumpQuote } from "./PersonalGuide";
import { Wait } from "../Wait";

type GuideState = ReturnType<typeof useGuide>;

export function AnswerEvaluation({ view, kind, names, paperId, onJump, canExplain = true }: {
  view: CardView; kind: GuideQuestion["kind"]; names: Record<string, string>; paperId: string; onJump: JumpQuote;
  canExplain?: boolean;
}) {
  const { ui, msg, t } = useI18n();
  const a = msg.panel.answerCards;
  const toast = useToast();
  const [flagged, setFlagged] = useState(false);
  const evaluation = view.evaluation!;
  const flag = async () => {
    try {
      await api.markEvaluationWrong(paperId, view.card!.id, "");
      setFlagged(true);
      toast(a.flagSavedToast);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : a.flagFailedToast);
    }
  };
  return (
    <div className={`evaluation ov-${evaluation.overall}`}>
      <div className="evhead">
        <b>{overallLabel(evaluation.overall, ui)}</b>
        <button className="flag-btn" onClick={() => void flag()} disabled={flagged}>{flagged ? a.flaggedBtn : a.flagBtn}</button>
      </div>
      {evaluation.verdicts.map((verdict) => (
        <div className="verdict" key={verdict.concept_id}>
          <span className={`vk vk-${verdict.verdict}`}>{verdictLabel(verdict.verdict, ui)}</span>
          <span className="vname">{names[verdict.concept_id] ?? ""}</span>
          {(() => {
            const level = provenLevel(kind, verdict.verdict, evaluation.overall);
            const levelLabel = level === 3 ? a.levelApply : a.levelExplain;
            return canExplain && level >= 2 && <span className="levelup">{t(a.levelUpBadge, { level: levelLabel })}</span>;
          })()}
          <div>{verdict.comment}</div>
          {verdict.citations.map((quote, n) => (
            <AuthorQuote key={n} quote={quote.quote} page={quote.page} label={msg.panel.personalGuide.verifiedQuoteLabel} onJump={() => onJump(quote)} />
          ))}
        </div>
      ))}
      <details className="reference">
        <summary>{a.referenceSummary}</summary>
        <SourcedText item={evaluation.reference} onJump={onJump} />
      </details>
      {evaluation.advice && <div className="advice">{t(a.nextAdvicePrefix, { advice: evaluation.advice })}</div>}
    </div>
  );
}

function Card({ question, view, state, names, paperId, onJump }: {
  question: GuideQuestion; view: CardView; state: GuideState; names: Record<string, string>; paperId: string; onJump: JumpQuote;
}) {
  const { ui, msg, t } = useI18n();
  const a = msg.panel.answerCards;
  const [editing, setEditing] = useState(!view.card);
  const [draft, setDraft] = useState(view.card?.text ?? "");
  const page = state.page!;
  const hint = lengthHint(draft, ui);
  const submit = async (evaluate: boolean) => {
    if (await state.answer(question.index, draft.trim(), evaluate)) setEditing(false);
  };
  return (
    <div className={`step${view.evaluation ? " done" : ""}`}>
      <h4><span className="num">{question.index + 1}</span>{t(a.questionTitleSuffix, { kind: questionKindLabel(question.kind, ui) })}</h4>
      <div className="prompt">{questionKindHint(question.kind, ui)}</div>
      <div className="q">{question.text}</div>
      {editing ? (
        <>
          <label className="sr-only" htmlFor={`ans-${question.index}`}>{a.yourAnswerLabel}</label>
          <textarea id={`ans-${question.index}`} className="usernote" value={draft} onChange={(e) => setDraft(e.target.value)}
            placeholder={a.answerPlaceholder} maxLength={2000} />
          {hint && <div className="tag">{hint}</div>}
          <div className="row">
            <button className="primary sm" disabled={!draft.trim() || state.busy} onClick={() => void submit(page.evaluate_configured)}>
              {page.evaluate_configured ? a.submitEvaluate : a.submitOnly}
            </button>
            {page.evaluate_configured && <button className="ghost" disabled={!draft.trim() || state.busy} onClick={() => void submit(false)}>{a.saveDraft}</button>}
            {view.card && <button className="ghost" onClick={() => { setEditing(false); setDraft(view.card!.text); }}>{msg.common.cancel}</button>}
            <span className="tag">{page.evaluate_configured ? t(a.evaluateCostPrefix, { cost: costHint(page.evaluate_estimated_usd, ui) }) : a.needEvaluateModel}</span>
          </div>
        </>
      ) : view.card && (
        <>
          <UserText text={view.card.text} />
          <div className="row" style={{ marginTop: 4 }}>
            <button className="ghost" onClick={() => setEditing(true)} disabled={waiting(view.evaluation_state)}
              title={waiting(view.evaluation_state) ? a.editDisabledTitle : undefined}>{a.editBtn}</button>
            {view.revisions > 1 && <span className="tag">{t(a.revisionsHint, { n: view.revisions - 1 })}</span>}
            {!view.evaluation && view.evaluation_state === "none" && (
              <button className="ghost" disabled={state.busy} onClick={() => state.evaluate(view.card!.id)}>{a.evaluateBtn}</button>
            )}
          </div>
        </>
      )}
      {waiting(view.evaluation_state) && (
        <div className="gen-wait"><Wait>{a.evaluatingWait}</Wait></div>
      )}
      {view.evaluation_state === "failed" && <div className="warnbox">{a.evaluateFailed}</div>}
      {view.evaluation_state === "budget_exceeded" && <div className="warnbox">{a.evaluateBudget}</div>}
      {view.evaluation && !editing && <AnswerEvaluation view={view} kind={question.kind} names={names} paperId={paperId} onJump={onJump} />}
    </div>
  );
}

export function AnswerCards({ state, paperId, onJump, onOpenGuide }: {
  state: GuideState; paperId: string; onJump: JumpQuote; onOpenGuide: () => void;
}) {
  const { msg, t } = useI18n();
  const a = msg.panel.answerCards;
  const guide = state.page?.view.guide;
  if (!guide) {
    return (
      <div className="step">
        <h4>{a.emptyTitle}</h4>
        <div className="prompt">{a.emptyDesc}</div>
        <button className="ghost" onClick={onOpenGuide}>{a.goGuideBtn}</button>
      </div>
    );
  }
  const names = Object.fromEntries(guide.concepts.map((c) => [c.concept_id, c.name]));
  const error = state.error && <div className="warnbox" role="alert">{state.error}</div>;
  const answered = state.page!.cards.filter((c) => c.card).length;
  return (
    <>
      <div className="cardhead">
        <b>{a.headerTitle}</b>
        <span className="tag">{t(a.answeredProgress, { answered })}</span>
        <div className="meter"><i style={{ width: `${(answered / 3) * 100}%` }} /></div>
      </div>
      {error}
      {guide.questions.map((question) => (
        <Card key={`${guide.id}-${question.index}`} question={question} view={state.page!.cards[question.index]}
          state={state} names={names} paperId={paperId} onJump={onJump} />
      ))}
    </>
  );
}
