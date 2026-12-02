import { dueWhen, type AnswerCard, type Evaluation, type JobState, type MasteryState, type MergeView, type Rating, type RelatedView, type UserAnswer } from "./guidance.ts";
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { Mastery } from "./types";

export type ConceptStatus = "index" | "pending" | "learning" | "mastered" | "dismissed";
export type ConceptRole = "core" | "prerequisite" | "mentioned";
export type StatusFilter = "all" | "learning" | "mastered" | "dismissed";
export type Grouping = "recent" | "paper" | "kind";
export type ConceptKind = "method" | "dataset" | "metric" | "task" | "theory" | "tool" | "other";
export type Stance = "track" | "dismiss";

export interface Alias { name: string; language: string | null }
export interface Named { name: string; aliases: Alias[] }
export interface AuthorDefinition { quote: string; page: number }

export interface MyConcept extends Named {
  concept_id: string; status: ConceptStatus; level: Mastery; due_at: string | null; papers: number;
  kind: ConceptKind | null;
  line: { text: string; authorship: "user" | "author"; paper_id: string | null; page: number | null } | null;
  touched_at: string | null;
}
export interface MyConceptRow { group: string; group_title: string; concept: MyConcept }
export interface StatusCounts { learning: number; mastered: number; pending: number; dismissed: number }
export interface Page { total: number; limit: number; offset: number }
export interface MyConceptsPage extends Page { items: MyConceptRow[]; concepts: number; counts: StatusCounts }

export interface PendingConcept extends Named {
  concept_id: string; role: ConceptRole; definition: AuthorDefinition | null; kind: ConceptKind | null;
}
export interface PendingPaper { paper_id: string; title: string; read_at: string; total: number; concepts: PendingConcept[] }
export interface PendingPage { items: PendingPaper[]; papers: number; concepts: number; limit: number; offset: number }

export interface ConceptState { concept_id: string; status: ConceptStatus; mastery: MasteryState }
export interface PaperConceptLink { paper_id: string; title: string }
export interface PaperConceptState extends Named {
  concept_id: string; root_id: string; role: ConceptRole; definition: AuthorDefinition | null;
  status: ConceptStatus; level: Mastery; kind: ConceptKind | null;
  other_papers?: PaperConceptLink[];
}

export interface ReviewSummary {
  due: number; next_due_at: string | null; tomorrow: number;
  learning: number; mastered: number; pending: number; session_limit: number;
}
export interface SourcePage { paper_id: string; page: number; quote: string | null }
export interface PastAnswer {
  card_id: string; paper_id: string; question: string; text: string;
  verdict: UserAnswer["verdict"]; overall: UserAnswer["overall"];
}
export interface ReviewPrompt {
  form: "reanswer" | "explain" | "recognize";
  prompt: string | null;
  reference: "user" | "author" | "model" | "source";
  answers: PastAnswer[]; definition: SourcePage | null; model_text: string | null; source: SourcePage | null;
}
export interface ReviewItem extends Named {
  concept_id: string; status: ConceptStatus; level: Mastery; reviews: number; due_at: string | null;
  prompt: ReviewPrompt; paper_titles: Record<string, string>;
  review_key: string; recall: RecallView | null;
}
export interface RecallView {
  card: AnswerCard & { paper_id: string; concept_id: string; review_key: string; review_question: { form: ReviewPrompt["form"]; kind: "understand" | "compare" | "transfer" } };
  evaluation: Evaluation | null; evaluation_state: JobState;
  evaluate_configured: boolean; evaluate_estimated_usd: number | null;
}
export interface ReviewSession { items: ReviewItem[]; due: number; limit: number }

export interface Appearance {
  paper_id: string; title: string; page: number; role: ConceptRole; read: boolean;
  definition: string | null; stale: boolean;
}
export interface ConceptNoteView {
  concept_id: string;
  body: string;
  revision: number;
  updated_at: string | null;
}
export interface PersonalDetail extends Named {
  concept_id: string; status: ConceptStatus; mastery: MasteryState;
  appearances: Appearance[]; answers: UserAnswer[]; related: RelatedView[];
  merged: { merge_id: string; concept_id: string; name: string }[]; merges: MergeView[];
  reviews: { created_at: string; rating: Rating }[];
  user_note?: ConceptNoteView | null;
}

export function conceptStatusLabel(status: ConceptStatus, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].knowledge.conceptStatuses[status];
}

export function kindLabel(kind: ConceptKind | null | "", ui: UILanguage = getUILanguage()): string {
  const kinds = MESSAGES[ui].knowledge.conceptKinds;
  return kind ? kinds[kind] : kinds.unclassified;
}

export function mergeSourceLabel(source: MergeView["source"], ui: UILanguage = getUILanguage()): string {
  const k = MESSAGES[ui].knowledge;
  return source === "rule" ? k.mergeSourceRule : k.mergeSourceModel;
}

export function conceptRoleLabel(role: ConceptRole, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].knowledge.conceptRoles[role];
}

export function ratingMeaning(rating: Rating, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].knowledge.ratingMeaning[rating];
}

export function masteryLevelLabel(level: Mastery, ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].knowledge.levels[`l${level}`];
}

export function hasMore(page: Page, shown: number): boolean {
  return page.offset + shown < page.total;
}

export function translation(item: Named): string {
  const zh = item.aliases.find((alias) => alias.language?.startsWith("zh") && alias.name !== item.name);
  return zh?.name ?? "";
}

function dayDiff(from: Date, to: Date): number {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  return Math.round((start(to) - start(from)) / 86_400_000);
}

export function weekLabel(weekStart: string, now: Date = new Date(), ui: UILanguage = getUILanguage()): string {
  const k = MESSAGES[ui].knowledge;
  if (!weekStart) return k.weekEarlier;
  const [y, m, d] = weekStart.split("-").map(Number);
  const start = new Date(y, m - 1, d);
  const days = dayDiff(start, now);
  if (days < 7) return k.weekThis;
  if (days < 14) return k.weekLast;
  const monthKey = `m${m}` as keyof typeof k.monthsShort;
  return formatMessage(k.weekOfDate, { month: k.monthsShort[monthKey] ?? String(m), day: d });
}

export function groupLabel(row: MyConceptRow, grouping: Grouping, now: Date = new Date(), ui: UILanguage = getUILanguage()): string {
  if (grouping === "recent") return weekLabel(row.group, now, ui);
  if (grouping === "kind") return kindLabel(row.group as ConceptKind | "", ui);
  const k = MESSAGES[ui].knowledge;
  return row.group ? formatMessage(k.paperWrap, { title: row.group_title }) : k.noReadPaperGroup;
}

export type ReviewBar =
  | { kind: "due"; text: string }
  | { kind: "later"; text: string }
  | { kind: "empty"; text: string };

export function reviewBar(summary: ReviewSummary, now: Date = new Date(), ui: UILanguage = getUILanguage()): ReviewBar {
  const k = MESSAGES[ui].knowledge;
  if (summary.due > 0) return { kind: "due", text: formatMessage(k.reviewBarDue, { n: summary.due }) };
  if (summary.learning + summary.mastered > 0) {
    const when = dueWhen(summary.next_due_at, now, ui);
    return { kind: "later", text: when ? formatMessage(k.reviewBarLaterNext, { when }) : k.reviewBarLaterNone };
  }
  return {
    kind: "empty",
    text: summary.pending > 0 ? k.reviewBarEmptyPending : k.reviewBarEmptyFresh,
  };
}

export const RATING_KEYS: Record<string, Rating> = { "1": "remembered", "2": "fuzzy", "3": "forgot" };

export function promptTitle(item: ReviewItem, ui: UILanguage = getUILanguage()): string {
  const r = MESSAGES[ui].review;
  const zh = translation(item);
  const name = zh ? formatMessage(r.nameWithAlias, { zh, name: item.name }) : item.name;
  if (item.prompt.form === "reanswer") return item.prompt.prompt ?? formatMessage(r.reanswerFallback, { name });
  if (item.prompt.form === "recognize") return r.recognizePrompt;
  const sep = ui === "zh-CN" && /[A-Za-z0-9)]$/.test(name) ? " " : "";
  return `${r.explainPrefix}${name}${sep}${r.explainSuffix}`;
}

export interface SessionTally { remembered: number; fuzzy: number; forgot: number; skipped: number }

export function tally(results: (Rating | "skipped")[]): SessionTally {
  const count = (value: Rating | "skipped") => results.filter((r) => r === value).length;
  return { remembered: count("remembered"), fuzzy: count("fuzzy"), forgot: count("forgot"), skipped: count("skipped") };
}
