// 检索词和术语表的编辑（第 7.2 节，docs/TOPIC-DRAFT.md）：草稿与当前检索式转成编辑表，编辑表转成请求体。纯函数，可单测。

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

export function addAnchorPaper(editor: Editor, text: string): { editor: Editor; error: string | null } {
  const doi = parseDoi(text);
  if (!doi) return { editor, error: "这不是一个 DOI。DOI 形如 10.1177/02783649241305153，可以在论文首页或出版社页面找到。" };
  if (editor.anchorPapers.some((paper) => paper.doi === doi)) return { editor, error: "这篇论文已经在列表里了。" };
  if (editor.anchorPapers.length >= MAX_ANCHOR_PAPERS) return { editor, error: `锚点论文最多 ${MAX_ANCHOR_PAPERS} 篇。` };
  return { editor: { ...editor, anchorPapers: [...editor.anchorPapers, { doi, title: null }] }, error: null };
}

export function anchorAdvice(editor: Editor): string | null {
  const terms = editor.include.filter((row) => row.term.trim());
  if (terms.length < 2 || terms.some((row) => row.anchor) || editor.anchorPapers.length > 0) return null;
  return "还没有标“必须出现”的词：任意一个词命中的论文都会被取回，范围宽的词会带来大量无关论文。如果你限定了具体对象（某个数据集、方法、模型），把它标为必须出现。";
}

const ERRORS: Record<string, string> = {
  topic_save_failed: "没有保存成功：课题文件写不进去，可能是数据目录不可写或磁盘满了。",
  topic_changed_on_disk: "课题文件在别处被改过。刷新页面看到最新内容后再改。",
  query_invalid: "检索词有问题：至少要有一个，排除词不能和检索词重复。",
  glossary_invalid: "术语表有一行写法为空，请补上或删掉。",
  anchor_doi_invalid: "锚点论文里有一个 DOI 写得不对，请检查后再保存。",
  topic_settings_unavailable: "当前处于只读运行模式，暂不支持在页面里修改课题。",
};

/** 服务端的错误码换成能照着做的话；不认识的原样显示。 */
export const queryError = (message: string) => ERRORS[message] ?? message;

/** 草稿里这个词的选择理由；不是草稿里的词（研究者自己加的）返回 null。 */
export function reasonFor(draft: QueryDraft | null, kind: "include" | "exclude", term: string): string | null {
  const items = draft ? (kind === "include" ? draft.include : draft.exclude) : [];
  return items.find((item) => key(item.term) === key(term))?.reason ?? null;
}

export const splitList = (text: string) => text.split(/[,，;；\n]/).map((s) => s.trim()).filter(Boolean);

export function queryBody(editor: Editor): { body: QueryBody | null; error: string | null } {
  const include = editor.include
    .filter((row) => row.term.trim())
    .map((row) => ({ term: row.term.trim(), synonyms: splitList(row.synonyms), anchor: row.anchor }));
  if (include.length === 0) return { body: null, error: "至少要有一个检索词。" };
  const exclude = editor.exclude.map((t) => t.trim()).filter(Boolean);
  const used = new Set(include.flatMap((row) => [row.term, ...row.synonyms]).map(key));
  const clash = exclude.find((t) => used.has(key(t)));
  if (clash) return { body: null, error: `排除词“${clash}”同时也是检索词，请删掉其中一个。` };
  const rows = editor.glossary.filter((row) => row.term.trim() || row.translation.trim() || row.definition.trim());
  const half = rows.find((row) => !row.term.trim() || !row.translation.trim());
  if (half) {
    return { body: null, error: half.term.trim() ? `术语“${half.term.trim()}”还没有译名，填上或删掉这一行。` : `有一条术语只填了译名“${half.translation.trim()}”，请补上原文写法或删掉这一行。` };
  }
  const glossary = rows.map((row) => ({ forms: splitList(row.term), translation: row.translation.trim(), definition: row.definition.trim() || null }));
  return { body: { include, anchor_dois: editor.anchorPapers.map((paper) => paper.doi), exclude, glossary }, error: null };
}
