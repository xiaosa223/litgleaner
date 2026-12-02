import { ArrowUpRight, Check, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { answerNote, ratingLabel, RATINGS, type Rating } from "../guidance";
import { useI18n } from "../i18n";
import {
  promptTitle, RATING_KEYS, ratingMeaning, tally,
  type RecallView, type ReviewItem, type ReviewSession as Session,
} from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { goBack, paths } from "../router";
import { AuthorQuote, ModelText, SpaLink, UserText, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";
import { RecallFeedback } from "./RecallFeedback";

type Result = Rating | "skipped";

function typing(target: EventTarget | null): boolean {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement;
}

function Reference({ item }: { item: ReviewItem }) {
  const { msg, t, ui } = useI18n();
  const { prompt } = item;
  const title = (paperId: string) => item.paper_titles[paperId] ?? "";
  if (prompt.form === "recognize" && prompt.definition) {
    return (
      <>
        <div className="lbl">{t(msg.review.refAnswerPrefix, { name: item.name })}</div>
        <AuthorQuote quote={prompt.definition.quote ?? ""} page={prompt.definition.page} />
      </>
    );
  }
  if (prompt.reference === "user") {
    return (
      <>
        <div className="lbl"><span className="badge b-user">{msg.common.youBadge}</span>{msg.review.refYouWrote}</div>
        {prompt.answers.map((answer) => (
          <div key={answer.card_id} className="kanswer">
            <UserText text={answer.text} />
            {answerNote(answer.verdict, answer.overall, ui) && <div className={`tag ${answer.verdict === "misunderstood" ? "warn-text" : ""}`}>{answerNote(answer.verdict, answer.overall, ui)}</div>}
            <div className="tag">{t(msg.knowledge.paperWrap, { title: title(answer.paper_id) })}</div>
          </div>
        ))}
      </>
    );
  }
  if (prompt.reference === "author" && prompt.definition) {
    return (
      <>
        <div className="lbl">{t(msg.review.refPaperDef, { title: title(prompt.definition.paper_id) })}</div>
        <AuthorQuote quote={prompt.definition.quote ?? ""} page={prompt.definition.page} />
      </>
    );
  }
  if (prompt.reference === "model" && prompt.model_text) {
    return <><div className="lbl">{msg.review.refGuideExplain}</div><ModelText text={prompt.model_text} /></>;
  }
  return <div className="tag">{msg.review.refEmpty}</div>;
}

function Card({ item, index, total, saving, onRate, onSkip }: {
  item: ReviewItem; index: number; total: number; saving: boolean;
  onRate: (rating: Rating, cardId?: string) => void; onSkip: (action: "known" | "dismiss") => void;
}) {
  const { msg, t, ui } = useI18n();
  const toast = useToast();
  const [draft, setDraft] = useState(item.recall?.card.text ?? "");
  const [revealed, setRevealed] = useState(item.recall !== null);
  const [recall, setRecall] = useState<RecallView | null>(item.recall);
  const [storing, setStoring] = useState(false);
  const inFlight = useRef(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const reveal = async () => {
    if (inFlight.current || saving) return;
    inFlight.current = true;
    setStoring(true);
    try {
      if (draft.trim()) setRecall(await api.saveRecall(item.concept_id, item.review_key, draft));
      setRevealed(true);
      area.current?.blur();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.review.recallSaveFailed);
    } finally {
      inFlight.current = false;
      setStoring(false);
    }
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const write = typing(event.target);
      if (!revealed && ((event.key === " " && !write) || (event.key === "Enter" && (event.metaKey || event.ctrlKey)))) {
        event.preventDefault();
        void reveal();
      }
      if (revealed && !saving && !storing && RATING_KEYS[event.key] && !write) onRate(RATING_KEYS[event.key], recall?.card.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [revealed, saving, storing, onRate, recall, draft]);
  const source = item.prompt.source;
  return (
    <div className="rs-card">
      <div className="tag">{t(msg.review.cardIndex, { current: index + 1, total })}</div>
      <h2 className="rs-q">{promptTitle(item, ui)}</h2>
      {item.prompt.form === "recognize" && item.prompt.prompt && <blockquote className="author rs-masked">{item.prompt.prompt}</blockquote>}
      <label className="sr-only" htmlFor="recall">{msg.review.recallLabel}</label>
      <textarea id="recall" ref={area} className="usernote" value={draft} onChange={(e) => setDraft(e.target.value)}
        placeholder={msg.review.recallPlaceholder} maxLength={2000} readOnly={revealed || storing} />
      {!revealed && (
        <div className="row">
          <button className="primary sm" disabled={storing || saving} onClick={() => void reveal()}>{storing ? msg.common.saving : msg.review.showRefBtn}</button>
          <span className="tag">{msg.review.showRefHint}</span>
          <span className="tag"><kbd>{msg.review.keySpace}</kbd>{msg.review.shortcutOrNote}<kbd>⌘/Ctrl</kbd>+<kbd>Enter</kbd></span>
        </div>
      )}
      {revealed && (
        <div className="rs-ref">
          <Reference item={item} />
          {recall && <RecallFeedback view={recall} name={item.name} onChange={setRecall} disabled={saving} />}
          <div className="lbl">{msg.review.compareHeading}</div>
          <div className="rs-rate" role="group" aria-label={msg.review.selfRateAria}>
            {RATINGS.map((rating, n) => (
              <button key={rating} className="ghost rs-rating" disabled={saving || storing} onClick={() => onRate(rating, recall?.card.id)}>
                <b><kbd>{n + 1}</kbd> {ratingLabel(rating, ui)}</b>
                <span>{ratingMeaning(rating, ui)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="rs-side">
        {source && <SpaLink className="link" href={paperPageLink(source.paper_id, source.page)}>{msg.review.backToSource}<ArrowUpRight size={12} aria-hidden /></SpaLink>}
        {item.level < 2 && <button className="link-btn" disabled={saving} onClick={() => onSkip("known")}>{msg.review.alreadyKnown}</button>}
        <button className="link-btn" disabled={saving} onClick={() => onSkip("dismiss")}>{msg.review.dismissReview}</button>
      </div>
    </div>
  );
}

function Summary({ results }: { results: Result[] }) {
  const { msg, t, ui } = useI18n();
  const [summary] = useAsync((signal?: AbortSignal) => api.knowledgeSummary(signal), []);
  const counts = tally(results);
  return (
    <div className="rs-card rs-done">
      {results.length > 0 && <div className="done-mark" aria-hidden><Check size={26} strokeWidth={2.5} /></div>}
      <h2 className="rs-q">{results.length > 0 ? msg.review.summaryDone : msg.review.summaryEmpty}</h2>
      {results.length > 0 && (
        <p>{RATINGS.map((r) => `${ratingLabel(r, ui)} ${counts[r]}`).join(" · ")}{counts.skipped > 0 ? t(msg.review.summarySkipped, { n: counts.skipped }) : ""}</p>
      )}
      {summary.state === "ready" && (
        <p className="tag">
          {t(msg.review.summaryTomorrow, {
            tomorrow: summary.data.tomorrow,
            dueSuffix: summary.data.due > 0 ? t(msg.review.summaryDueRemaining, { due: summary.data.due }) : "",
          })}
        </p>
      )}
      <div className="row" style={{ justifyContent: "center" }}>
        <button className="primary sm" onClick={() => goBack(paths.knowledge)}>{msg.common.back}</button>
      </div>
    </div>
  );
}

function Run({ session }: { session: Session }) {
  const { msg } = useI18n();
  const toast = useToast();
  const [results, setResults] = useState<Result[]>([]);
  const [saving, setSaving] = useState(false);
  const item = session.items[results.length];
  const record = async (result: Result, save: () => Promise<unknown>) => {
    setSaving(true);
    try {
      await save();
      setResults((items) => [...items, result]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.review.recordFailed);
    } finally {
      setSaving(false);
    }
  };
  if (!item) return <Summary results={results} />;
  const rate = (rating: Rating, cardId?: string) => void record(rating, () => api.rateReview(item.concept_id, rating, cardId));
  const skip = (action: "known" | "dismiss") => void record("skipped", () =>
    action === "known" ? api.setMastery(item.concept_id, 2) : api.setStance(item.concept_id, "dismiss"));
  return <Card key={item.concept_id} item={item} index={results.length} total={session.items.length} saving={saving} onRate={rate} onSkip={skip} />;
}

export function ReviewSession() {
  const { msg } = useI18n();
  const [loaded] = useAsync((signal?: AbortSignal) => api.reviewSession(signal), []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector(".modal")) return;
      if (typing(event.target)) {
        (event.target as HTMLElement).blur();
        return;
      }
      goBack(paths.knowledge);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <main className="rs" aria-label={msg.review.sessionAria}>
      <header className="rs-head">
        <b>{msg.review.sessionTitle}</b>
        <span className="tag">{msg.review.selfRateNoModelHint}</span>
        <button className="ghost rs-close" aria-label={msg.review.exitAria} title={msg.review.exitAria} onClick={() => goBack(paths.knowledge)}><X size={16} aria-hidden /></button>
      </header>
      {loaded.state === "loading" && <div className="view-msg"><Wait>{msg.review.preparing}</Wait></div>}
      {loaded.state === "error" && <div className="view-msg" role="alert">{loaded.message}</div>}
      {loaded.state === "ready" && <Run session={loaded.data} />}
    </main>
  );
}
