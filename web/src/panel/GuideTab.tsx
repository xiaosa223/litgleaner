import { useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { doiUrl } from "../identify";
import { paths } from "../router";
import type { ReadingMemory, ReadingRelation, RelationKind } from "../topicExport";
import type { AssessmentEntry, PaperView } from "../types";
import { AuthorQuote, ModelText, SpaLink, useToast, UserText } from "../ui";
import { useAsync } from "../useAsync";
import type { useGuide } from "../useGuide";
import { MetadataPrompt } from "./Metadata";
import { PersonalGuide, type JumpQuote } from "./PersonalGuide";
import { PrincipleBox } from "../PrincipleBox";

function relationDirectionLabel(
  kind: RelationKind,
  direction: ReadingRelation["direction"],
  labels: Record<
    | "extendsIn"
    | "extendsOut"
    | "usesIn"
    | "usesOut"
    | "comparesIn"
    | "comparesOut"
    | "contradicts"
    | "similar_approach"
    | "same_problem",
    string
  >,
): string {
  switch (kind) {
    case "extends": return direction === "incoming" ? labels.extendsIn : labels.extendsOut;
    case "uses_method_of": return direction === "incoming" ? labels.usesIn : labels.usesOut;
    case "compares_with": return direction === "incoming" ? labels.comparesIn : labels.comparesOut;
    case "contradicts": return labels.contradicts;
    case "similar_approach": return labels.similar_approach;
    case "same_problem": return labels.same_problem;
  }
}

function ScoreLine({ entry }: { entry: AssessmentEntry }) {
  const { msg, t } = useI18n();
  const g = msg.panel.guideTab;
  const notes = [
    entry.provisional && g.provisionalScore,
    entry.undetermined.length > 0 && t(g.undeterminedScore, { items: entry.undetermined.join(g.undeterminedJoiner) }),
    entry.stale && g.staleScore,
  ].filter(Boolean);
  return (
    <div className="row" style={{ marginTop: 0 }}>
      <span className="score" style={{ fontSize: 16 }}>{entry.score}</span>
      <span className="lvl">{entry.tier_label}</span>
      <span className="tag">{entry.topic_name}{notes.length ? ` · ${notes.join(" · ")}` : ""}</span>
    </div>
  );
}

function RelationCard({ paperId, item, onJump, onChanged }: {
  paperId: string; item: ReadingRelation; onJump: JumpQuote; onChanged: () => void;
}) {
  const { msg } = useI18n();
  const g = msg.panel.guideTab;
  const toast = useToast();
  const [changing, setChanging] = useState(false);
  const [nextKind, setNextKind] = useState<RelationKind>(item.relation.kind);
  const [busy, setBusy] = useState(false);
  const ownEvidence = item.relation.paper_a === paperId ? item.relation.evidence_a : item.relation.evidence_b;
  const otherEvidence = item.relation.paper_a === paperId ? item.relation.evidence_b : item.relation.evidence_a;
  const statusText = (g.readingStatuses as Record<string, string>)[item.paper.reading_status] ?? "";

  const submit = async (action: "confirm" | "reject" | "change", kind?: RelationKind) => {
    if (busy) return;
    setBusy(true);
    try {
      await api.relationFeedback(item.relation.id, { request_id: crypto.randomUUID(), action, kind });
      setChanging(false);
      toast(action === "confirm" ? g.relationConfirmedToast : action === "reject" ? g.relationRejectedToast : g.relationUpdatedToast);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.actionFailed);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="step done" style={{ marginTop: 8 }}>
      <div className="row" style={{ marginTop: 0, gap: 6, flexWrap: "wrap" }}>
        <span className="badge b-state">{relationDirectionLabel(item.relation.kind, item.direction, g.relationDirection)}</span>
        {item.relation.source === "user" && <span className="badge b-user">{g.relationConfirmedBadge}</span>}
        {statusText && <span className="tag">{statusText}</span>}
        <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
      </div>
      <ModelText text={item.relation.explanation} />
      <AuthorQuote quote={ownEvidence.quote} page={ownEvidence.page} label={g.relationThisPaperEvidence}
        onJump={() => onJump({ page: ownEvidence.page, quote: ownEvidence.quote })} />
      <AuthorQuote quote={otherEvidence.quote} page={otherEvidence.page} label={g.relationOtherPaperEvidence} />
      {item.note && (
        <>
          <div className="lbl"><span className="badge b-user">{msg.common.youBadge}</span>{g.relationYouWroteEarlier}</div>
          <UserText text={item.note.text + (item.note.truncated ? "…" : "")} />
        </>
      )}
      <div className="rel-actions">
        <button type="button" className="ghost sm" disabled={busy || item.relation.source === "user"} onClick={() => void submit("confirm")}>
          {item.relation.source === "user" ? g.relationConfirmedBadge : g.relationAccurateBtn}
        </button>
        <button type="button" className="ghost sm" disabled={busy} onClick={() => void submit("reject")}>{g.relationInaccurateBtn}</button>
        <button type="button" className="ghost sm" disabled={busy} onClick={() => { setNextKind(item.relation.kind); setChanging((v) => !v); }}>
          {g.relationChangeBtn}
        </button>
      </div>
      {changing && (
        <div className="rel-actions" style={{ marginTop: 6 }}>
          <select className="pick" aria-label={g.relationSelectKindAria} value={nextKind} onChange={(e) => setNextKind(e.target.value as RelationKind)} disabled={busy}>
            {(Object.entries(g.relationKinds) as [RelationKind, string][]).map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
          <button type="button" className="primary sm" disabled={busy} onClick={() => void submit("change", nextKind)}>{g.relationConfirmChangeBtn}</button>
          <button type="button" className="ghost sm" disabled={busy} onClick={() => setChanging(false)}>{msg.common.cancel}</button>
        </div>
      )}
    </div>
  );
}

function ReadingMemoryBox({ paperId, onJump }: { paperId: string; onJump: JumpQuote }) {
  const { ui, msg, t } = useI18n();
  const g = msg.panel.guideTab;
  const statuses = g.readingStatuses as Record<string, string>;
  const [state, reloadMemory] = useAsync((signal?: AbortSignal) => api.readingMemory(paperId, signal), [paperId]);
  if (state.state !== "ready") return null;
  const memory: ReadingMemory = state.data;
  const cites = memory.citations.filter((item) => item.cites.length > 0);
  const citedBy = memory.citations.filter((item) => item.cited_by.length > 0);
  const mentions = memory.mentions ?? [];
  if (memory.relations.length === 0 && cites.length === 0 && citedBy.length === 0 && mentions.length === 0) return null;

  return (
    <div className="sec">
      <h4>{g.readingMemoryTitle}</h4>
      {memory.relations.map((item) => <RelationCard key={item.relation.id} paperId={paperId} item={item} onJump={onJump} onChanged={reloadMemory} />)}
      {mentions.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <div className="tag">{t(g.mentionsCount, { title: msg.knowledge.mentionsTitle, n: mentions.length })}</div>
          <ul className="list" style={{ marginTop: 4 }}>
            {mentions.map((item) => {
              const linkPaperId = item.target_paper_id === paperId ? item.source_paper_id : item.target_paper_id;
              const linkTitle = item.target_paper_id === paperId ? item.source_paper_title : item.target_paper_title;
              return (
                <li key={item.id}>
                  <SpaLink className="link" href={paths.paper(linkPaperId)}>{linkTitle}</SpaLink>
                  {statuses[item.target_reading_status] && item.target_paper_id !== paperId && (
                    <span className="tag"> · {statuses[item.target_reading_status]}</span>
                  )}
                  <span className="tag">{ui === "en" ? ` · "${item.matched_term}"` : ` · “${item.matched_term}”`}</span>
                  {item.target_note_excerpt && <div className="tag"><span className="badge b-user">{msg.panel.notesTab.noteLabel}</span> {item.target_note_excerpt}</div>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {cites.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <div className="tag">{t(g.citesInLibrary, { n: cites.length })}</div>
          <ul className="list" style={{ marginTop: 4 }}>
            {cites.map((item) => (
              <li key={`cites-${item.paper.paper_id}`}>
                <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
                {statuses[item.paper.reading_status] && <span className="tag"> · {statuses[item.paper.reading_status]}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {citedBy.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <div className="tag">{t(g.citedByInLibrary, { n: citedBy.length })}</div>
          <ul className="list" style={{ marginTop: 4 }}>
            {citedBy.map((item) => (
              <li key={`cited-${item.paper.paper_id}`}>
                <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
                {statuses[item.paper.reading_status] && <span className="tag"> · {statuses[item.paper.reading_status]}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function GuideTab({ paper, guide, onJump, onJumpSection, onOpenCard, onChange }: {
  paper: PaperView; guide: ReturnType<typeof useGuide>; onJump: JumpQuote;
  onJumpSection?: (section: string) => void; onOpenCard?: () => void; onChange: () => void;
}) {
  const { msg, t } = useI18n();
  const g = msg.panel.guideTab;
  const summary = paper.extraction?.summary;
  const scores = Object.entries(paper.assessments);
  const authors = paper.authors.slice(0, 8).join(msg.common.authorSeparator) + (paper.authors.length > 8 ? msg.common.authorsEtAlSuffix : "");
  return (
    <>
      <div className="sec">
        <h4>{g.thisPaper}</h4>
        <div style={{ font: "600 15px/1.45 var(--serif)" }}>{paper.title}</div>
        <div className="tag" style={{ marginTop: 4, fontSize: 12 }}>
          {[authors, paper.venue, paper.published_at].filter(Boolean).join(" · ")}
        </div>
        <div className="meta-links">
          {paper.doi && (
            <a className="link" href={doiUrl(paper.doi)} target="_blank" rel="noopener noreferrer">doi:{paper.doi}</a>
          )}
          {paper.source_format && (
            <span className="badge b-state" title={g.agentNativeTitle}>
              {t(g.agentNativeBadge, { format: paper.source_format === "html" ? "HTML5" : paper.source_format === "jats_xml" ? "JATS XML" : paper.source_format })}
            </span>
          )}
          <MetadataPrompt paper={paper} onSaved={onChange} />
        </div>
      </div>
      <ReadingMemoryBox paperId={paper.paper_id} onJump={onJump} />
      <PersonalGuide state={guide} onJump={onJump} onJumpSection={onJumpSection} onOpenCard={onOpenCard} />
      <PrincipleBox paperId={paper.paper_id} canAsk={paper.has_document} onJump={onJump} />
      {scores.length > 0 && (
        <div className="sec">
          <h4>{g.readingScoreTitle}</h4>
          {scores.map(([topic, entry]) => <ScoreLine key={topic} entry={entry} />)}
        </div>
      )}
      {typeof summary === "string" && summary && (
        <div className="sec"><h4>{g.oneSentenceTitle}</h4><ModelText text={summary} /></div>
      )}
      <div className="sec">
        <h4>{g.abstractTitle}</h4>
        {paper.abstract
          ? <p style={{ margin: 0, font: "14px/1.7 var(--serif)" }}>{paper.abstract}</p>
          : <div className="empty-note">{g.noAbstract}</div>}
      </div>
    </>
  );
}
