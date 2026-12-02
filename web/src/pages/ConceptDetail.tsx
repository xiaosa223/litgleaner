import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { answerNote, dueLabel, ratingLabel } from "../guidance";
import { useI18n } from "../i18n";
import { conceptRoleLabel, conceptStatusLabel, masteryLevelLabel, translation, type Appearance, type PersonalDetail } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import type { Mastery } from "../types";
import { SpaLink, UserText, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { MergeList, Related } from "./ConceptLinks";
import { SavedRecall } from "./RecallFeedback";

const ORDER: Mastery[] = [0, 1, 2, 3];

function Definitions({ items }: { items: Appearance[] }) {
  const { msg, t } = useI18n();
  const defined = items.filter((item) => item.definition);
  if (defined.length === 0) return <div className="tag">{msg.knowledge.noVerifiedDefinitions}</div>;
  return (
    <div className="kdefs">
      {defined.map((item) => (
        <blockquote key={item.paper_id} className="author">
          <span className="badge b-author">{msg.common.authorQuote}</span> {t(msg.canvas.quoteWrap, { quote: item.definition ?? "" })}
          <div className="tag kdef-src">
            <SpaLink className="link" href={paperPageLink(item.paper_id, item.page)}>{t(msg.knowledge.paperPageWrap, { title: item.title, page: item.page + 1 })}<ArrowUpRight size={12} aria-hidden /></SpaLink>
            {item.stale && msg.knowledge.staleSuffix}
          </div>
        </blockquote>
      ))}
    </div>
  );
}

function Level({ detail, onChanged }: { detail: PersonalDetail; onChanged: () => void }) {
  const { msg, ui } = useI18n();
  const toast = useToast();
  const setLevel = async (level: Mastery) => {
    try {
      await api.setMastery(detail.concept_id, level);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    }
  };
  return (
    <>
      <div className="lbl">{msg.knowledge.masteryTitle}</div>
      <div className="seg" role="group" aria-label={msg.knowledge.masteryAria}>
        {ORDER.map((n) => <button key={n} aria-pressed={detail.mastery.level === n} onClick={() => void setLevel(n)}>{masteryLevelLabel(n, ui)}</button>)}
      </div>
      <div className="tag" style={{ marginTop: 4 }}>
        {detail.mastery.overridden ? msg.knowledge.masteryOverriddenHint : msg.knowledge.masteryAutoHint}
      </div>
    </>
  );
}

function NoteEditor({ detail, onChanged }: { detail: PersonalDetail; onChanged: () => void }) {
  const toast = useToast();
  const { msg } = useI18n();
  const initial = detail.user_note?.body ?? "";
  const [draft, setDraft] = useState(initial);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDraft(detail.user_note?.body ?? "");
  }, [detail.concept_id, detail.user_note?.body]);

  const save = async (nextBody: string) => {
    if (saving) return;
    setSaving(true);
    try {
      await api.saveConceptNote(detail.concept_id, nextBody);
      toast(nextBody.trim() ? msg.knowledge.noteSaved : msg.knowledge.noteCleared);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.knowledge.noteSaveFailed);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="lbl"><span className="badge b-user">{msg.common.youBadge}</span>{msg.knowledge.noteTitle}</div>
      <textarea
        className="field"
        rows={3}
        value={draft}
        placeholder={msg.knowledge.notePlaceholder}
        disabled={saving}
        onChange={(e) => setDraft(e.target.value)}
      />
      <div className="row" style={{ marginTop: 6, gap: 6 }}>
        <button type="button" className="primary sm" disabled={saving || draft === initial} onClick={() => void save(draft)}>
          {msg.knowledge.noteSave}
        </button>
        {initial.trim() && (
          <button type="button" className="ghost sm" disabled={saving} onClick={() => { setDraft(""); void save(""); }}>
            {msg.knowledge.noteClear}
          </button>
        )}
      </div>
    </>
  );
}

function Body({ detail, onSelect, onChanged }: { detail: PersonalDetail; onSelect: (id: string) => void; onChanged: () => void }) {
  const { msg, t, ui } = useI18n();
  const zh = translation(detail);
  return (
    <>
      <h3>{detail.name}</h3>
      <div className="z">{zh && `${zh} · `}{conceptStatusLabel(detail.status, ui)}{detail.mastery.due_at && ` · ${dueLabel(detail.mastery.due_at, new Date(), ui)}`}</div>
      <ConceptStance conceptId={detail.concept_id} status={detail.status} name={detail.name} onChanged={onChanged} />
      <Level detail={detail} onChanged={onChanged} />
      <NoteEditor detail={detail} onChanged={onChanged} />
      <div className="lbl">{msg.knowledge.definitionsTitle}</div>
      <Definitions items={detail.appearances} />
      <div className="lbl"><span className="badge b-user">{msg.common.youBadge}</span>{msg.knowledge.yourAnswersTitle}</div>
      {detail.answers.length > 0
        ? detail.answers.map((answer) => (
          <div key={answer.card_id} className="kanswer">
            <UserText text={answer.text} />
            {answerNote(answer.verdict, answer.overall, ui) && <div className={`tag ${answer.verdict === "misunderstood" ? "warn-text" : ""}`}>{answerNote(answer.verdict, answer.overall, ui)}</div>}
            <div className="tag">{t(msg.knowledge.answeredPrompt, { question: answer.question })} · <SpaLink className="link" href={paperPageLink(answer.paper_id, null)}>{t(msg.knowledge.paperWrap, { title: answer.paper_title })}</SpaLink></div>
            {answer.is_recall && <SavedRecall cardId={answer.card_id} name={detail.name} onChanged={onChanged} />}
          </div>
        ))
        : <div className="tag">{msg.knowledge.noAnswersYet}</div>}
      <Related related={detail.related} merged={detail.merged} onSelect={onSelect} onChanged={onChanged} />
      {detail.merges.length > 0 && <MergeList merges={detail.merges} title={msg.knowledge.possibleMergesTitle} onChanged={onChanged} />}
      <div className="lbl">{msg.knowledge.appearsInTitle}</div>
      <ul className="kappear">
        {detail.appearances.map((item) => (
          <li key={item.paper_id}>
            <SpaLink className="link" href={paperPageLink(item.paper_id, item.page)}>{t(msg.knowledge.paperPageWrap, { title: item.title, page: item.page + 1 })}</SpaLink>
            <span className="tag"> · {conceptRoleLabel(item.role, ui)}{item.read ? "" : msg.knowledge.unreadSuffix}</span>
          </li>
        ))}
      </ul>
      <div className="lbl">{msg.knowledge.reviewHistoryTitle}</div>
      {detail.reviews.length > 0
        ? <ul className="kappear">{detail.reviews.map((r) => <li key={r.created_at} className="tag">{new Date(r.created_at).toLocaleDateString(ui === "en" ? "en-US" : "zh-CN")} · {ratingLabel(r.rating, ui)}</li>)}</ul>
        : <div className="tag">{msg.knowledge.noReviewsYet}</div>}
    </>
  );
}

export function ConceptDetail({ conceptId, onSelect, onChanged }: { conceptId: string; onSelect: (id: string) => void; onChanged: () => void }) {
  const { msg } = useI18n();
  const [loaded, reload] = useAsync((signal?: AbortSignal) => api.personalConcept(conceptId, signal), [conceptId]);
  const changed = () => { reload(); onChanged(); };
  return (
    <aside className="panel-card detail kdetail" aria-label={msg.knowledge.detailAria}>
      {loaded.state === "loading" && <div className="skeleton" aria-busy aria-label={msg.knowledge.detailLoadingAria} />}
      {loaded.state === "error" && <div className="view-msg">{loaded.message}</div>}
      {loaded.state === "ready" && <Body detail={loaded.data} onSelect={onSelect} onChanged={changed} />}
    </aside>
  );
}
