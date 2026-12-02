// 个性化导读、回答卡片、掌握程度与复习的数据结构和纯逻辑（第 12.7 节）。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { Mastery } from "./types";

export type QuestionKind = "understand" | "compare" | "transfer";
export type Treatment = "full" | "remind" | "brief";
export type JobState = "none" | "queued" | "retrying" | "failed" | "configuration_required" | "budget_exceeded";

export interface Quote { page: number; quote: string }
export interface Sourced { text: string; citations: Quote[]; inference: boolean }

export interface GuideConcept {
  concept_id: string; name: string; level: Mastery; treatment: Treatment;
  explanation: Sourced;
  analogy: { concept_id: string | null; name: string; text: string; breaks: string } | null;
  anchor: string | null;
}
export interface GuideQuestion {
  index: number; kind: QuestionKind; text: string; concept_ids: string[];
  section: string | null; goal_id: string | null;
}
export interface Guide {
  id: string; paper_id: string; created_at: string; model: string; knowledge_empty: boolean;
  overview: Sourced; concepts: GuideConcept[]; questions: GuideQuestion[];
  sections: { section: string; why: string }[];
}
export interface AnswerCard { id: string; question_index: number; revision: number; text: string; created_at: string }
export interface Evaluation {
  id: string; card_id: string; overall: "correct" | "partial" | "incorrect";
  verdicts: { concept_id: string; verdict: "correct" | "missing" | "misunderstood"; comment: string; citations: Quote[] }[];
  reference: Sourced; advice: string;
}
export interface CardView {
  question_index: number; card: AnswerCard | null; revisions: number;
  evaluation: Evaluation | null; evaluation_state: JobState;
}
export interface GuidePage {
  view: {
    paper_id: string; guide: Guide | null; stale: boolean; job: JobState; unavailable: string | null;
    plan: {
      configured: boolean; plan_hash: string | null; estimated_usd: number | null; knowledge_empty: boolean;
      concepts: { concept_id: string; name: string; level: Mastery }[];
    } | null;
  };
  cards: CardView[];
  evaluate_configured: boolean;
  evaluate_estimated_usd: number | null;
}

export interface MasteryState {
  level: Mastery; overridden: boolean; due_at: string | null; step: number; remembered: number; reviews: number;
}
export interface UserAnswer {
  card_id: string; paper_id: string; paper_title: string; question: string; text: string; created_at: string;
  verdict: "correct" | "missing" | "misunderstood" | null;
  overall: "correct" | "partial" | "incorrect" | null;
  is_recall: boolean;
}

/** 回答旁的评价提示：理解偏了的要明确提醒，避免复习时把错误理解当参照。 */
export function answerNote(
  verdict: UserAnswer["verdict"],
  overall: UserAnswer["overall"] = null,
  ui: UILanguage = getUILanguage(),
): string | null {
  const g = MESSAGES[ui].panel.guidance;
  if (verdict === "misunderstood") return g.answerNoteMisunderstood;
  if (verdict === "missing") return g.answerNoteMissing;
  if (overall === "partial" || overall === "incorrect") return g.answerNoteOtherInaccurate;
  return null;
}
export interface RelatedView {
  link_id: string; kind: "prerequisite" | "similar" | "contrast"; direction: "out" | "in";
  concept_id: string; name: string; reason: string; confirmed: boolean;
}
export interface MergeView {
  merge_id: string; from_id: string; from_name: string; into_id: string; into_name: string; reason: string;
  source: "model" | "rule";
}

/** 关系的读法：前置是有方向的，相似、对比不分方向。 */
export function relationLabel(item: RelatedView, ui: UILanguage = getUILanguage()): string {
  const g = MESSAGES[ui].panel.guidance;
  if (item.kind === "prerequisite") return item.direction === "out" ? g.relationPrereqOut : g.relationPrereqIn;
  return item.kind === "similar" ? g.relationSimilar : g.relationContrast;
}
export type Rating = "remembered" | "fuzzy" | "forgot";

export const RATINGS: Rating[] = ["remembered", "fuzzy", "forgot"];

export const questionKindLabel = (kind: QuestionKind, ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].panel.guidance.kinds[kind];

export const questionKindHint = (kind: QuestionKind, ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].panel.guidance.kindHints[kind];

export const treatmentLabel = (treatment: Treatment, ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].panel.guidance.treatments[treatment];

export const verdictLabel = (
  verdict: Evaluation["verdicts"][number]["verdict"],
  ui: UILanguage = getUILanguage(),
): string => MESSAGES[ui].panel.guidance.verdicts[verdict];

export const overallLabel = (overall: Evaluation["overall"], ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].panel.guidance.overall[overall];

export const ratingLabel = (rating: Rating, ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].panel.guidance.ratings[rating];

/** 后台还在跑、需要继续轮询的状态。 */
export const waiting = (state: JobState) => state === "queued" || state === "retrying";

export function guideWaiting(page: GuidePage | null): boolean {
  if (!page) return false;
  return waiting(page.view.job) || page.cards.some((card) => waiting(card.evaluation_state));
}

/** 费用提示：有历史平均费用时给出数字，否则只说明会调用模型。 */
export function costHint(usd: number | null, ui: UILanguage = getUILanguage()): string {
  const g = MESSAGES[ui].panel.guidance;
  if (usd === null) return g.costUnknown;
  if (usd < 0.001) return g.costLessThanMill;
  return formatMessage(g.costApprox, { amount: usd < 0.01 ? usd.toFixed(3) : usd.toFixed(2) });
}

/** 字数提示：一到三句话，太长时提醒精简。 */
export function lengthHint(text: string, ui: UILanguage = getUILanguage()): string | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const sentences = trimmed.split(/[。！？.!?]+\s*/).filter(Boolean).length;
  if (sentences > 4 || trimmed.length > 400) return MESSAGES[ui].panel.guidance.lengthTooLong;
  return null;
}

export function dueLabel(dueAt: string | null, now: Date = new Date(), ui: UILanguage = getUILanguage()): string {
  if (!dueAt) return "";
  const g = MESSAGES[ui].panel.guidance;
  const days = Math.ceil((new Date(dueAt).getTime() - now.getTime()) / 86_400_000);
  if (days <= 0) return g.dueToday;
  return days === 1 ? g.dueTomorrow : formatMessage(g.dueInDays, { days });
}

export function dueWhen(dueAt: string | null, now: Date = new Date(), ui: UILanguage = getUILanguage()): string {
  if (!dueAt) return "";
  const g = MESSAGES[ui].panel.guidance;
  const days = Math.ceil((new Date(dueAt).getTime() - now.getTime()) / 86_400_000);
  if (days <= 0) return g.whenToday;
  return days === 1 ? g.whenTomorrow : formatMessage(g.whenInDays, { days });
}

/** 一次评价让这个概念达到的等级（与后端 domain/mastery.py 的 evaluation_level 同规则）。 */
export function provenLevel(kind: QuestionKind, verdict: Evaluation["verdicts"][number]["verdict"], overall: Evaluation["overall"]): Mastery {
  if (verdict !== "correct") return 1;
  return kind !== "understand" && overall === "correct" ? 3 : 2;
}

export type MetadataField = "title" | "authors" | "venue" | "published_at";
export interface MetadataView {
  paper_id: string; pending: boolean;
  corrected: Partial<Record<MetadataField, string>>;
  title_suggestion: string | null;
}
