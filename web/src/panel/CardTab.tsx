import { GoalLabel } from "../GoalLabel";
import { useI18n } from "../i18n";
import {
  facetMarkClass,
  verifiedHighlights,
  type CodeDataItem,
  type ExtractionEvidence,
  type FacetHighlight,
  type SeminarQuestion,
} from "../topicExport";
import type { AssessmentEntry, GoalLink, PaperView, ReadingStatus } from "../types";
import { AuthorQuote, ModelText } from "../ui";
import type { useGuide } from "../useGuide";
import { AnswerCards } from "./AnswerCards";
import { PaperConcepts } from "./PaperConcepts";
import type { JumpQuote } from "./PersonalGuide";

interface Limitation {
  text: string;
  source: "author" | "inferred";
  quote?: string | null;
  page?: number | null;
  verified?: boolean;
}

const TEXT_FIELD_KEYS = ["summary", "innovation", "conclusion"] as const;
const SINGLE_EVIDENCE_KEYS = ["problem", "prior_gap", "approach", "method"] as const;
const LIST_EVIDENCE_KEYS = ["claims", "datasets", "metrics", "results"] as const;
const STATUS_KEYS: ReadingStatus[] = ["queued", "reading", "read", "abandoned"];

function EvidenceRow({ item, onJump }: { item: ExtractionEvidence; onJump: JumpQuote }) {
  const { msg } = useI18n();
  const validPage = typeof item.page === "number" && item.page >= 0 ? item.page : null;
  return (
    <div style={{ marginTop: 6 }}>
      <ModelText text={item.text} />
      {item.quote && item.verified && validPage !== null && (
        <AuthorQuote quote={item.quote} page={validPage} label={msg.panel.personalGuide.verifiedQuoteLabel} onJump={() => onJump({ page: validPage, quote: item.quote })} />
      )}
      {item.quote && item.verified === false && (
        <div className="tag">{msg.panel.cardTab.unverifiedCitation}</div>
      )}
    </div>
  );
}

function GoalSection({ step, groups, onJump }: {
  step: number; groups: { topicId: string; entry: AssessmentEntry; links: GoalLink[] }[]; onJump: JumpQuote;
}) {
  const { msg } = useI18n();
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>{msg.panel.cardTab.goalSectionTitle}</h4>
      {groups.map(({ topicId, entry, links }) => (
        <div key={topicId} style={{ marginTop: 6 }}>
          <div className="tag" style={{ fontWeight: 600 }}>{entry.topic_name}</div>
          {links.map((link, idx) => (
            <div key={`${link.goal_id}-${idx}`} style={{ marginTop: 6 }}>
              <GoalLabel id={link.goal_id} topicId={topicId} goalNames={entry.goals} />
              <ModelText text={link.reuse} />
              {link.quote && link.verified && (
                <AuthorQuote quote={link.quote} page={link.page} label={msg.panel.personalGuide.verifiedQuoteLabel}
                  onJump={link.page !== null ? () => onJump({ page: link.page!, quote: link.quote! }) : undefined} />
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function CodeDataSection({ step, items, onJump }: { step: number; items: CodeDataItem[]; onJump: JumpQuote }) {
  const { msg } = useI18n();
  const c = msg.panel.cardTab;
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>{c.codeDataTitle}</h4>
      {items.map((item, idx) => {
        const page = typeof item.page === "number" && item.page >= 0 ? item.page : null;
        return (
          <div key={idx} style={{ marginTop: 6 }}>
            <div className="row" style={{ marginTop: 0, gap: 6 }}>
              <span className="badge b-state">{item.kind === "code" ? c.codeTag : c.dataTag} · {c.availability[item.availability]}</span>
              {item.url && /^https?:\/\//i.test(item.url) && (
                <a className="link" href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>
              )}
            </div>
            <ModelText text={item.text} />
            {item.quote && item.verified && page !== null && (
              <AuthorQuote quote={item.quote} page={page} label={msg.panel.personalGuide.verifiedQuoteLabel} onJump={() => onJump({ page, quote: item.quote! })} />
            )}
          </div>
        );
      })}
    </div>
  );
}

function QuestionsSection({ step, items, onJump }: { step: number; items: SeminarQuestion[]; onJump: JumpQuote }) {
  const { msg } = useI18n();
  const c = msg.panel.cardTab;
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>{c.seminarTitle}</h4>
      <div className="prompt">{c.seminarPrompt}</div>
      {items.map((item, idx) => (
        <div key={idx} style={{ marginTop: 8 }}>
          <div style={{ fontWeight: 600, fontSize: 13.5 }}>{idx + 1}. {item.question}</div>
          {item.answer ? <EvidenceRow item={item.answer} onJump={onJump} /> : <div className="tag">{c.noDirectAnswer}</div>}
        </div>
      ))}
    </div>
  );
}

function HighlightsSection({ step, items, onJump }: { step: number; items: FacetHighlight[]; onJump: JumpQuote }) {
  const { msg } = useI18n();
  const c = msg.panel.cardTab;
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>{c.highlightsTitle}</h4>
      <div className="prompt">{c.highlightsPrompt}</div>
      {items.map((item, idx) => (
        <div key={idx} style={{ marginTop: 6 }}>
          <mark className={facetMarkClass(item.kind)} style={{ fontSize: 12, padding: "1px 6px" }}>{c.facets[item.kind]}</mark>
          <AuthorQuote quote={item.quote} page={item.page} label={msg.panel.personalGuide.verifiedQuoteLabel} onJump={() => onJump({ page: item.page, quote: item.quote })} />
        </div>
      ))}
    </div>
  );
}

function LimitationsSection({ step, items, onJump }: { step: number; items: Limitation[]; onJump: JumpQuote }) {
  const { msg } = useI18n();
  const c = msg.panel.cardTab;
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>{c.limitationsTitle}</h4>
      <div className="prompt">{c.limitationsPrompt}</div>
      {items.map((item, i) => {
        const page = typeof item.page === "number" && item.page >= 0 ? item.page : null;
        return (
          <div key={i} style={{ marginTop: 6 }}>
            <ModelText text={item.text} kind={item.source === "inferred" ? "inferred" : "model"} />
            {item.quote && item.verified && (
              <AuthorQuote quote={item.quote} page={page} onJump={page !== null ? () => onJump({ page, quote: item.quote! }) : undefined} />
            )}
            {item.source === "author" && !item.verified && <div className="tag">{c.unverifiedCitation}</div>}
          </div>
        );
      })}
    </div>
  );
}

function parseCardData(paper: PaperView, fieldsDict: ReturnType<typeof useI18n>["msg"]["panel"]["cardTab"]["fields"]) {
  const data = paper.extraction ?? {};
  return {
    data,
    limitations: (data.limitations as Limitation[] | undefined) ?? [],
    codeData: (data.code_data as CodeDataItem[] | undefined) ?? [],
    questions: ((data.questions as SeminarQuestion[] | undefined) ?? []).filter((q) => typeof q?.question === "string" && q.question),
    highlights: verifiedHighlights(paper.extraction),
    fields: TEXT_FIELD_KEYS
      .filter((key) => typeof data[key] === "string" && data[key])
      .map((key) => [key, fieldsDict[key].title, fieldsDict[key].prompt] as const),
    singleEvidences: SINGLE_EVIDENCE_KEYS.flatMap((key) => {
      const item = data[key] as ExtractionEvidence | null | undefined;
      return item && typeof item.text === "string" ? [{ key, title: fieldsDict[key].title, prompt: fieldsDict[key].prompt, item }] : [];
    }),
    listEvidences: LIST_EVIDENCE_KEYS.flatMap((key) => {
      const items = (data[key] as ExtractionEvidence[] | undefined) ?? [];
      return items.length > 0 ? [{ key, title: fieldsDict[key], items }] : [];
    }),
    goalGroups: Object.entries(paper.assessments).flatMap(([topicId, entry]) =>
      entry.goal_links && entry.goal_links.length > 0 ? [{ topicId, entry, links: entry.goal_links }] : [],
    ),
  };
}

export function CardTab({ paper, onStatus, guide, onJump, onOpenGuide }: {
  paper: PaperView; onStatus: (status: ReadingStatus) => void; guide: ReturnType<typeof useGuide>; onJump: JumpQuote; onOpenGuide: () => void;
}) {
  const { msg } = useI18n();
  const c = msg.panel.cardTab;
  const { data, limitations, codeData, questions, highlights, fields, singleEvidences, listEvidences, goalGroups } = parseCardData(paper, c.fields);
  let step = 0;

  return (
    <>
      <AnswerCards state={guide} paperId={paper.paper_id} onJump={onJump} onOpenGuide={onOpenGuide} />
      <div className="cardhead" style={{ marginTop: 18 }}>
        <b>{c.cardTitle}</b>
        {paper.extraction_stale && <span className="badge b-state">{c.staleBadge}</span>}
        <select className="pick" style={{ marginLeft: "auto" }} aria-label={msg.reader.readingStatusLabel} value={paper.reading?.status ?? "reading"} onChange={(e) => onStatus(e.target.value as ReadingStatus)}>
          {STATUS_KEYS.map((key) => <option key={key} value={key}>{msg.panel.guideTab.readingStatuses[key]}</option>)}
        </select>
      </div>
      {!paper.extraction && <div className="empty-note" style={{ marginTop: 12 }}>{c.emptyExtraction}</div>}
      {goalGroups.length > 0 && <GoalSection step={++step} groups={goalGroups} onJump={onJump} />}
      {fields.map(([key, title, prompt]) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <ModelText text={data[key] as string} />
        </div>
      ))}
      {singleEvidences.map(({ key, title, prompt, item }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <EvidenceRow item={item} onJump={onJump} />
        </div>
      ))}
      {listEvidences.map(({ key, title, items }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          {items.map((item, idx) => <EvidenceRow key={idx} item={item} onJump={onJump} />)}
        </div>
      ))}
      {codeData.length > 0 && <CodeDataSection step={++step} items={codeData} onJump={onJump} />}
      {questions.length > 0 && <QuestionsSection step={++step} items={questions} onJump={onJump} />}
      {highlights.length > 0 && <HighlightsSection step={++step} items={highlights} onJump={onJump} />}
      <PaperConcepts paperId={paper.paper_id} />
      {limitations.length > 0 && <LimitationsSection step={++step} items={limitations} onJump={onJump} />}
    </>
  );
}
