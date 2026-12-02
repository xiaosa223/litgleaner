// 检索词和术语表的编辑（第 7.2 节，docs/TOPIC-DRAFT.md）：草稿与当前检索式转成编辑表，编辑表转成请求体。纯函数，可单测。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export interface DraftTerm { term: string; reason: string; synonyms: string[]; anchor?: boolean }
export interface AnchorWork { title: string; reason: string; doi: string | null }
export interface AnchorPaper { doi: string; title: string | null }
export interface GlossaryItem { forms: string[]; translation: string; definition: string | null; source: string | null }

export interface QueryDraft {
  topic_id: string; plan_hash: string; model: string; created_at: string; reading_language: string;
  include: DraftTerm[]; exclude: { term: string; reason: string }[]; glossary: GlossaryItem[];
  seed_titles: string[]; warnings: string[]; anchor_works?: AnchorWork[];
}

export interface TopicQuery {
  include: string[]; synonyms: Record<string, string[]>; exclude: string[];
  anchors?: string[]; anchor_papers?: AnchorPaper[];
}

export interface SuggestedVenue { venue: string; issn: string | null; count: number; matched_sets: string[] }
export interface DraftView {
  topic_id: string; draft: QueryDraft | null; stale: boolean; current: TopicQuery; glossary: GlossaryItem[];
  suggested_venues?: SuggestedVenue[];
}
export interface DraftPreview {
  topic_id: string; plan_hash: string; estimated_usd: number | null; cached: boolean;
  seed_titles: string[]; seeds_missing: string[]; current: TopicQuery;
  suggested_venues?: SuggestedVenue[];
}
export interface DraftStatus { job_key: string; status: "pending" | "done" | "dead"; draft: QueryDraft | null; cost_usd: number; last_error: string | null }

export interface Editor {
  include: { term: string; synonyms: string; anchor: boolean }[];
  anchorPapers: AnchorPaper[];
  exclude: string[];
  glossary: { term: string; translation: string; definition: string }[]; // term：原文写法，多个用逗号分隔
}

export interface QueryBody {
  include: { term: string; synonyms: string[]; anchor: boolean }[];
  anchor_dois: string[];
  exclude: string[];
  glossary: { forms: string[]; translation: string; definition: string | null }[];
}

const glossaryRows = (items: GlossaryItem[]) =>
  items.map((g) => ({ term: g.forms.join(", "), translation: g.translation, definition: g.definition ?? "" }));

const key = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();

export function editorFrom(query: TopicQuery, glossary: GlossaryItem[]): Editor {
  const anchors = new Set((query.anchors ?? []).map(key));
  return {
    include: query.include.map((term) => ({ term, synonyms: (query.synonyms[term] ?? []).join(", "), anchor: anchors.has(key(term)) })),
    anchorPapers: [...(query.anchor_papers ?? [])],
    exclude: [...query.exclude],
    glossary: glossaryRows(glossary),
  };
}

export function draftEditor(draft: QueryDraft): Editor {
  return {
    include: draft.include.map((t) => ({ term: t.term, synonyms: t.synonyms.join(", "), anchor: t.anchor === true })),
    anchorPapers: (draft.anchor_works ?? []).flatMap((work) => (work.doi ? [{ doi: work.doi, title: work.title }] : [])),
    exclude: draft.exclude.map((t) => t.term),
    glossary: glossaryRows(draft.glossary),
  };
}

export const unresolvedWorks = (draft: QueryDraft | null): AnchorWork[] => (draft?.anchor_works ?? []).filter((work) => !work.doi);

const DOI = /^10\.\d{4,9}\/\S+$/;
export const MAX_ANCHOR_PAPERS = 10;

export function parseDoi(text: string): string | null {
  const doi = text.trim().replace(/^(https?:\/\/)?(dx\.)?doi\.org\//i, "").replace(/^doi:\s*/i, "").toLowerCase();
  return DOI.test(doi) ? doi : null;
}

export function addAnchorPaper(
  editor: Editor,
  text: string,
  ui: UILanguage = getUILanguage(),
): { editor: Editor; error: string | null } {
  const q = MESSAGES[ui].topicQuery;
  const doi = parseDoi(text);
  if (!doi) return { editor, error: q.invalidDoi };
  if (editor.anchorPapers.some((paper) => paper.doi === doi)) return { editor, error: q.duplicateAnchor };
  if (editor.anchorPapers.length >= MAX_ANCHOR_PAPERS) return { editor, error: formatMessage(q.maxAnchors, { max: MAX_ANCHOR_PAPERS }) };
  return { editor: { ...editor, anchorPapers: [...editor.anchorPapers, { doi, title: null }] }, error: null };
}

export function anchorAdvice(editor: Editor, ui: UILanguage = getUILanguage()): string | null {
  const terms = editor.include.filter((row) => row.term.trim());
  if (terms.length < 2 || terms.some((row) => row.anchor) || editor.anchorPapers.length > 0) return null;
  return MESSAGES[ui].topicQuery.noAnchorAdvice;
}

/** 服务端的错误码换成能照着做的话；不认识的原样显示。 */
export function queryError(message: string, ui: UILanguage = getUILanguage()): string {
  const errors = MESSAGES[ui].topicQuery.errors as Record<string, string>;
  return errors[message] ?? message;
}

/** 草稿里这个词的选择理由；不是草稿里的词（研究者自己加的）返回 null。 */
export function reasonFor(draft: QueryDraft | null, kind: "include" | "exclude", term: string): string | null {
  const items = draft ? (kind === "include" ? draft.include : draft.exclude) : [];
  return items.find((item) => key(item.term) === key(term))?.reason ?? null;
}

export const splitList = (text: string) => text.split(/[,，;；\n]/).map((s) => s.trim()).filter(Boolean);

export function queryBody(
  editor: Editor,
  ui: UILanguage = getUILanguage(),
): { body: QueryBody | null; error: string | null } {
  const q = MESSAGES[ui].topicQuery;
  const include = editor.include
    .filter((row) => row.term.trim())
    .map((row) => ({ term: row.term.trim(), synonyms: splitList(row.synonyms), anchor: row.anchor }));
  if (include.length === 0) return { body: null, error: q.needOneTerm };
  const exclude = editor.exclude.map((t) => t.trim()).filter(Boolean);
  const used = new Set(include.flatMap((row) => [row.term, ...row.synonyms]).map(key));
  const clash = exclude.find((t) => used.has(key(t)));
  if (clash) return { body: null, error: formatMessage(q.clashTermError, { term: clash }) };
  const rows = editor.glossary.filter((row) => row.term.trim() || row.translation.trim() || row.definition.trim());
  const half = rows.find((row) => !row.term.trim() || !row.translation.trim());
  if (half) {
    return {
      body: null,
      error: half.term.trim()
        ? formatMessage(q.glossaryNoTranslation, { term: half.term.trim() })
        : formatMessage(q.glossaryNoSource, { translation: half.translation.trim() }),
    };
  }
  const glossary = rows.map((row) => ({ forms: splitList(row.term), translation: row.translation.trim(), definition: row.definition.trim() || null }));
  return { body: { include, anchor_dois: editor.anchorPapers.map((paper) => paper.doi), exclude, glossary }, error: null };
}
