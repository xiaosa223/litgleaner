import { dueLabel, type AnswerCard, type Evaluation, type JobState, type MasteryState, type MergeView, type Rating, type RelatedView, type UserAnswer } from "./guidance.ts";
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

export const STATUS_LABEL: Record<ConceptStatus, string> = {
  index: "未整理", pending: "待整理", learning: "在学", mastered: "已掌握", dismissed: "不用记",
};
export const KIND_LABEL: Record<ConceptKind, string> = {
  method: "方法", dataset: "数据集", metric: "指标", task: "任务", theory: "理论", tool: "工具", other: "其他",
};

export function kindLabel(kind: ConceptKind | null | ""): string {
  return kind ? KIND_LABEL[kind] : "未分类";
}

export function mergeSourceLabel(source: MergeView["source"]): string {
  return source === "rule" ? "规则提示" : "模型提议";
}

export const ROLE_LABEL: Record<ConceptRole, string> = { core: "核心", prerequisite: "前置", mentioned: "提到" };
export const RATING_MEANING: Record<Rating, string> = {
  remembered: "不看参照能说全",
  fuzzy: "想起来了，但不完整或很吃力",
  forgot: "说不出来",
};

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

export function weekLabel(weekStart: string, now: Date = new Date()): string {
  if (!weekStart) return "更早";
  const [y, m, d] = weekStart.split("-").map(Number);
  const start = new Date(y, m - 1, d);
  const days = dayDiff(start, now);
  if (days < 7) return "本周";
  if (days < 14) return "上周";
  return `${m} 月 ${d} 日那周`;
}

export function groupLabel(row: MyConceptRow, grouping: Grouping, now: Date = new Date()): string {
  if (grouping === "recent") return weekLabel(row.group, now);
  if (grouping === "kind") return kindLabel(row.group as ConceptKind | "");
  return row.group ? `《${row.group_title}》` : "没有对应的已读论文";
}

export type ReviewBar =
  | { kind: "due"; text: string }
  | { kind: "later"; text: string }
  | { kind: "empty"; text: string };

export function reviewBar(summary: ReviewSummary, now: Date = new Date()): ReviewBar {
  if (summary.due > 0) return { kind: "due", text: `${summary.due} 个概念到了复习时间` };
  if (summary.learning + summary.mastered > 0) {
    const next = dueLabel(summary.next_due_at, now);
    return { kind: "later", text: next ? `今天没有要复习的，下次：${next.replace(/复习$/, "")}` : "今天没有要复习的" };
  }
  return {
    kind: "empty",
    text: summary.pending > 0 ? "还没有在学的概念，从下面的待整理里挑几个“要学”" : "还没有在学的概念。读论文时在导读或读后卡片里点“要学”",
  };
}

export const RATING_KEYS: Record<string, Rating> = { "1": "remembered", "2": "fuzzy", "3": "forgot" };

export function promptTitle(item: ReviewItem): string {
  const zh = translation(item);
  const name = zh ? `${zh}（${item.name}）` : item.name;
  if (item.prompt.form === "reanswer") return item.prompt.prompt ?? `用自己的话说说：${name}`;
  if (item.prompt.form === "recognize") return "下面这段定义说的是哪个概念？";
  return `用自己的话说说：${name}${/[A-Za-z0-9)]$/.test(name) ? " " : ""}是什么？`;
}

export interface SessionTally { remembered: number; fuzzy: number; forgot: number; skipped: number }

export function tally(results: (Rating | "skipped")[]): SessionTally {
  const count = (value: Rating | "skipped") => results.filter((r) => r === value).length;
  return { remembered: count("remembered"), fuzzy: count("fuzzy"), forgot: count("forgot"), skipped: count("skipped") };
}
