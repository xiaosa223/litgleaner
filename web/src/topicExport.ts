import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { GoalLink } from "./types.ts";

export type RelationKind =
  | "extends"
  | "uses_method_of"
  | "compares_with"
  | "contradicts"
  | "similar_approach"
  | "same_problem";

export type RelationDirection = "outgoing" | "incoming" | "symmetric";

export interface RelationEvidence {
  paper_id: string;
  doc_key: string;
  page: number;
  quote: string;
}

export interface PaperRelation {
  id: string;
  paper_a: string;
  paper_b: string;
  kind: RelationKind;
  evidence_a: RelationEvidence;
  evidence_b: RelationEvidence;
  explanation: string;
  status?: string;
  source?: "model" | "user";
  feedback_id?: string | null;
}

export interface ReferenceAlias {
  scheme: string;
  value: string;
}

export interface ReferenceTarget {
  paper_id: string | null;
  aliases: ReferenceAlias[];
  title: string | null;
}

export interface CitationRecord {
  citing_paper_id: string;
  position: string;
  raw_text: string;
  source: string;
  source_position: number;
  cited_paper_id: string | null;
  cited_title: string | null;
  cited_aliases: ReferenceAlias[];
}

export interface ImportantWorkSupport {
  paper: MemoryPaper;
  citations: CitationRecord[];
}

export interface ImportantWork {
  target: ReferenceTarget;
  citing_count: number;
  citing_papers: ImportantWorkSupport[];
}

export interface ImportantWorksView {
  library_size: number;
  threshold: number;
  works: ImportantWork[];
  total: number;
  limit: number;
  offset: number;
}

export interface PaperCitationItem {
  citation: CitationRecord;
  citing_title: string;
  cited_paper_id: string | null;
  cited_title: string | null;
  note_excerpt?: string | null;
  cited_reading_status?: string | null;
}

export interface PaperCitationList {
  outgoing: PaperCitationItem[];
  incoming: PaperCitationItem[];
}

export interface MemoryPaper {
  paper_id: string;
  title: string;
  reading_status: string;
}

export interface UserNoteExcerpt {
  source_id: string;
  paper_id: string;
  text: string;
  page: number | null;
  truncated: boolean;
}

export interface ReadingRelation {
  relation: PaperRelation;
  paper: MemoryPaper;
  direction: RelationDirection;
  note: UserNoteExcerpt | null;
}

export interface ReadingCitation {
  paper: MemoryPaper;
  cites: { page: number | null; raw_text: string }[];
  cited_by: { page: number | null; raw_text: string }[];
  note: UserNoteExcerpt | null;
}

export interface PaperMentionView {
  id: string;
  source_kind: "paper_body" | "annotation" | "answer_card";
  source_paper_id: string;
  source_paper_title: string;
  target_paper_id: string;
  target_paper_title: string;
  page: number | null;
  matched_term: string;
  snippet: string;
  target_reading_status: string;
  target_note_excerpt: string | null;
}

export interface ReadingMemory {
  paper: MemoryPaper;
  relations: ReadingRelation[];
  citations: ReadingCitation[];
  total: number;
  mentions?: PaperMentionView[];
}

export interface ExtractionEvidence {
  text: string;
  quote: string;
  page: number;
  verified?: boolean;
}

export interface CodeDataItem {
  kind: "code" | "data";
  availability: "public" | "not_public" | "unknown";
  text: string;
  url: string | null;
  quote: string | null;
  page: number | null;
  verified?: boolean;
}

export type FacetKind = "goal" | "innovation" | "method" | "result";

export interface FacetHighlight {
  kind: FacetKind;
  quote: string;
  page: number;
  bbox?: [number, number, number, number] | null;
  verified?: boolean;
}

export interface SeminarQuestion {
  question: string;
  answer: ExtractionEvidence | null;
}

export function facetMarkClass(kind: FacetKind): string {
  return kind === "innovation" ? "hl hl-novelty" : `hl hl-${kind}`;
}

export function verifiedHighlights(extraction: Record<string, unknown> | null): FacetHighlight[] {
  const raw = extraction?.highlights;
  if (!Array.isArray(raw)) return [];
  return raw.filter((item): item is FacetHighlight => {
    if (typeof item !== "object" || item === null) return false;
    const candidate = item as Partial<FacetHighlight>;
    return (
      candidate.verified === true
      && typeof candidate.quote === "string"
      && candidate.quote.length > 0
      && typeof candidate.page === "number"
      && candidate.page >= 0
      && (candidate.kind === "goal" || candidate.kind === "innovation" || candidate.kind === "method" || candidate.kind === "result")
    );
  });
}

export interface ComparisonRow {
  paper_id: string;
  title: string;
  has_pdf: boolean;
  extraction: Record<string, unknown> | null;
  extraction_stale: boolean;
  reading_value: number | null;
  tier: string | null;
  score_stale: boolean;
  provisional: boolean | null;
  goal_links: GoalLink[];
  goals: Record<string, string>;
}

export interface TopicComparison {
  topic_id: string;
  topic_hash: string;
  total: number;
  tiers: string[];
  rows: ComparisonRow[];
}

export interface TopicReferences {
  topic_id: string;
  topic_hash: string;
  total: number;
  only_read: boolean;
  references: {
    bibtex: string;
    csl_json: string;
    gbt7714?: string;
    unverified_ids: string[];
    warnings: string[];
  };
  needs_verification: { id: string; title: string; authors: string[]; venue: string | null; published_at: string | null }[];
}

export interface OutlineGroup {
  name: string;
  description: string;
  goal_ids: string[];
  paper_ids: string[];
}

export interface OutlineGap {
  description: string;
  paper_ids: string[];
}

export interface OutlinePaper {
  paper_id: string;
  title: string;
  needs_verification: boolean;
}

export interface TopicOutline {
  id: string;
  topic_id: string;
  model: string;
  created_at: string;
  groups: OutlineGroup[];
  gaps: OutlineGap[];
  papers: OutlinePaper[];
  ungrouped: string[];
  warnings: string[];
}

export interface OutlinePreview {
  topic_id: string;
  plan_hash: string;
  total_papers: number;
  input_paper_ids: string[];
  omitted_paper_ids: string[];
  input_tokens: number;
  token_budget: number;
  estimated_usd: number | null;
  cached_outline_id: string | null;
  warnings: string[];
}

export interface OutlineStatus {
  job_key: string;
  status: "pending" | "done" | "dead";
  result: TopicOutline | null;
  cost_usd: number;
  last_error: string | null;
}

export interface OutlineView {
  topic_id: string;
  result: TopicOutline | null;
  total_papers: number;
  new_paper_ids: string[];
  ungrouped: string[];
  stale: boolean;
  stale_reasons: string[];
}

export function relationPhrase(
  kind: RelationKind,
  direction: RelationDirection,
  ui: UILanguage = getUILanguage(),
): string {
  const d = MESSAGES[ui].panel.guideTab.relationDirection;
  if (kind === "extends") return direction === "incoming" ? d.extendsIn : d.extendsOut;
  if (kind === "uses_method_of") return direction === "incoming" ? d.usesIn : d.usesOut;
  if (kind === "compares_with") return direction === "incoming" ? d.comparesIn : d.comparesOut;
  if (kind === "contradicts") return d.contradicts;
  if (kind === "similar_approach") return d.similar_approach;
  return d.same_problem;
}

export function cellSummary(
  extraction: Record<string, unknown> | null,
  key: string,
  limit = 3,
  ui: UILanguage = getUILanguage(),
): string {
  const e = MESSAGES[ui].topicExport;
  if (!extraction) return e.notExtracted;
  const value = extraction[key];
  if (!value) return "—";
  if (Array.isArray(value)) {
    const texts = value
      .map((item) => (typeof item === "object" && item !== null && "text" in item ? String((item as { text: unknown }).text) : ""))
      .filter(Boolean);
    if (texts.length === 0) return "—";
    const head = texts.slice(0, limit).join(e.semicolonJoiner);
    return texts.length > limit ? formatMessage(e.moreItems, { text: head, n: texts.length }) : head;
  }
  if (typeof value === "object" && "text" in value) return String((value as { text: unknown }).text);
  return typeof value === "string" ? value : "—";
}
