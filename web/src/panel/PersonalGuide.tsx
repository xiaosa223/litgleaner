// 个性化导读：按你的知识库讲解关键概念，给三个带着读的问题（第 12.2、12.7 节）。
// 生成要调用模型，先说明费用再由读者点击；知识库变了只提示，不自动重新生成。
import { Check, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import {
  costHint, questionKindHint, questionKindLabel, treatmentLabel,
  type GuideConcept, type Quote, type Sourced,
} from "../guidance";
import { useI18n } from "../i18n";
import type { PaperConceptState } from "../knowledgeBase";
import { usePaperConcepts } from "./PaperConcepts";
import type { useGuide } from "../useGuide";
import { AuthorQuote, ModelText, UserText, useToast } from "../ui";
import { Wait } from "../Wait";

type GuideState = ReturnType<typeof useGuide>;
export type JumpQuote = (quote: Quote) => void;

export function SourcedText({ item, onJump }: { item: Sourced; onJump: JumpQuote }) {
  const { msg } = useI18n();
  return (
    <>
      <ModelText text={item.text} kind={item.inference ? "inferred" : "model"} />
      {item.citations.map((quote, n) => (
        <AuthorQuote key={n} quote={quote.quote} page={quote.page} label={msg.panel.personalGuide.verifiedQuoteLabel} onJump={() => onJump(quote)} />
      ))}
    </>
  );
}

function ConceptItem({ concept, onJump, first, state, onChanged }: {
  concept: GuideConcept; onJump: JumpQuote; first: boolean; state: PaperConceptState | null; onChanged: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const p = msg.panel.personalGuide;
  const [open, setOpen] = useState(first && concept.treatment === "full");
  return (
    <li className={`gconcept t-${concept.treatment}`}>
      <button className="ghead" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="gname">{concept.name}</span>
        <span className={`pill tr-${concept.treatment}`}>{treatmentLabel(concept.treatment, ui)}</span>
        <ChevronRight className="chev" size={15} aria-hidden />
      </button>
      {state && <ConceptStance conceptId={state.concept_id} status={state.status} name={state.name} onChanged={onChanged} />}
      {open && (
        <div className="gbody">
          {concept.anchor && <><div className="lbl">{p.priorNoteLabel}</div><UserText text={concept.anchor} /></>}
          <SourcedText item={concept.explanation} onJump={onJump} />
          {concept.analogy && (
            <div className="analogy">
              <div className="lbl" style={{ marginTop: 0 }}>
                {t(p.analogyHeading, { known: concept.analogy.concept_id ? p.analogyKnownPrefix : "", name: concept.analogy.name })}
              </div>
              <div>{concept.analogy.text}</div>
              <div className="breaks"><b>{p.analogyBreaksLabel}</b>{concept.analogy.breaks}</div>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

/** 生成前先标出已经懂的概念：记为你自己定的“能解释”，导读就少讲这些；之后可以在知识库里改。 */
function Familiar({ state }: { state: GuideState }) {
  const { msg } = useI18n();
  const p = msg.panel.personalGuide;
  const toast = useToast();
  const [saving, setSaving] = useState<string | null>(null);
  const concepts = state.page?.view.plan?.concepts ?? [];
  if (concepts.length === 0) return null;
  const toggle = async (id: string, known: boolean) => {
    setSaving(id);
    try {
      await api.setMastery(id, known ? 1 : 2);
      state.reload();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    } finally {
      setSaving(null);
    }
  };
  return (
    <div className="familiar">
      <div className="tag">{p.familiarPrompt}</div>
      <div className="chips" role="group" aria-label={p.familiarAria}>
        {concepts.map((c) => {
          const known = c.level >= 2;
          return (
            <button key={c.concept_id} className="chip" aria-pressed={known} disabled={saving === c.concept_id}
              onClick={() => void toggle(c.concept_id, known)}>
              {known && <Check size={12} strokeWidth={2.5} aria-hidden />}{c.name}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Generate({ state }: { state: GuideState }) {
  const { ui, msg, t } = useI18n();
  const p = msg.panel.personalGuide;
  const { page, busy, generate } = state;
  const plan = page?.view.plan;
  const job = page?.view.job ?? "none";
  if (job === "queued" || job === "retrying") {
    return (
      <div className="gen-wait">
        <Wait>{t(p.waitPreparing, { retrying: job === "retrying" ? p.waitRetryingSuffix : "" })}</Wait>
      </div>
    );
  }
  const stale = page?.view.stale && page.view.guide;
  return (
    <div className={stale ? "gen-stale" : "gen-cta"}>
      {stale
        ? <span>{p.staleBanner}</span>
        : <span>{plan?.knowledge_empty ? p.emptyKnowledgeBanner : p.readyKnowledgeBanner}</span>}
      {!stale && <Familiar state={state} />}
      <div className="row">
        <button className={stale ? "ghost" : "primary sm"} onClick={generate} disabled={busy}>
          {stale ? p.regenerateBtn : p.generateBtn}
        </button>
        <span className="tag">{plan?.configured ? costHint(plan.estimated_usd, ui) : p.needGuideModel}</span>
      </div>
      {job === "failed" && <div className="warnbox">{p.failedBanner}</div>}
      {job === "budget_exceeded" && <div className="warnbox">{p.budgetBanner}</div>}
    </div>
  );
}

export function PersonalGuide({ state, onJump, onJumpSection, onOpenCard }: {
  state: GuideState; onJump: JumpQuote; onJumpSection?: (section: string) => void; onOpenCard?: () => void;
}) {
  const { msg } = useI18n();
  const { page, error } = state;
  if (!page) return error ? <div className="warnbox" role="alert">{error}</div> : <div className="skeleton" aria-busy aria-label={msg.panel.personalGuide.loadingAria} />;
  if (page.view.unavailable && !page.view.guide) return <div className="gen-stale" role="status">{page.view.unavailable}</div>;
  return <GuideBody state={state} page={page} onJump={onJump} onJumpSection={onJumpSection} onOpenCard={onOpenCard} />;
}

function GuideBody({ state, page, onJump, onJumpSection, onOpenCard }: {
  state: GuideState; page: NonNullable<GuideState["page"]>; onJump: JumpQuote;
  onJumpSection?: (section: string) => void; onOpenCard?: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const p = msg.panel.personalGuide;
  const { error } = state;
  const guide = page.view.guide;
  const concepts = usePaperConcepts(page.view.paper_id);
  const changed = () => { concepts.reload(); state.reload(); };
  return (
    <div className="pguide">
      {error && <div className="warnbox" role="alert">{error}</div>}
      {(!guide || page.view.stale || page.view.job !== "none") && <Generate state={state} />}
      {guide && (
        <>
          <div className="sec"><h4>{p.overviewTitle}</h4><SourcedText item={guide.overview} onJump={onJump} /></div>
          {guide.questions.length > 0 && (
            <div className="sec">
              <h4>{p.questionsTitle}</h4>
              <ol className="gq">
                {guide.questions.map((q) => (
                  <li key={q.index}>
                    <span className={`qk qk-${q.kind}`} title={questionKindHint(q.kind, ui)}>{questionKindLabel(q.kind, ui)}</span>
                    <span>{q.text}{q.section && <span className="tag"> · {q.section}</span>}</span>
                  </li>
                ))}
              </ol>
              <div className="row" style={{ marginTop: 6 }}>
                <span className="tag">{p.answerHint}</span>
                {onOpenCard && <button className="link-btn" onClick={onOpenCard}>{p.goAnswerBtn}</button>}
              </div>
            </div>
          )}
          {guide.concepts.length > 0 && (
            <div className="sec">
              <h4>{p.conceptsTitle}</h4>
              <ul className="list gconcepts">
                {guide.concepts.map((c, i) => <ConceptItem key={c.concept_id} concept={c} onJump={onJump} first={i === 0} state={concepts.find(c.concept_id)} onChanged={changed} />)}
              </ul>
            </div>
          )}
          {guide.sections.length > 0 && (
            <div className="sec">
              <h4>{p.sectionsTitle}</h4>
              <ul className="list">
                {guide.sections.map((s) => (
                  <li key={s.section}>
                    {onJumpSection
                      ? <button className="link-btn" style={{ fontWeight: 600, textAlign: "left" }} onClick={() => onJumpSection(s.section)}>{s.section}</button>
                      : <b>{s.section}</b>}
                    <div className="tag" style={{ fontSize: 12 }}>{s.why}</div>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="tag">{t(p.footerModel, { model: guide.model })}</div>
        </>
      )}
    </div>
  );
}
