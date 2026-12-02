// 课题页：调研轮次、调研前的费用说明、阅读路线、课题地图（第 7.5 节）。
// 只做数据到界面文字的转换，纯函数，可单测。接口说明见 docs/SURVEY.md、READING-ROUTE.md、TOPIC-MAP.md。

import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { SurveyCandidate } from "./surveyCandidates.ts";
import type { SurveyProgress } from "./surveySteps.ts";

/** GET /api/topics 的一项：所有课题，包括还没启用的。 */
export interface TopicSummary {
  id: string; name: string; goals: { id: string; text: string }[];
  status: "active" | "paused" | "new"; terms: number;
}

export function topicStatus(
  topic: Pick<TopicSummary, "status" | "terms">,
  ui: UILanguage = getUILanguage(),
): { label: string | null; hint: string | null } {
  const v = MESSAGES[ui].survey.view;
  const label = topic.status === "new" ? v.statusNew : topic.status === "paused" ? v.statusPaused : null;
  return { label, hint: topic.terms === 0 ? v.noTermsHint : null };
}

export interface SurveySource { source: string; mode: string; fetched: number; truncated: boolean; error: string | null }

export interface SurveyRound {
  number: number; run_id: string; iteration: number; started_at: string; finished_at: string;
  candidates: number; new_papers: number; passed: number; new_passed: number; undetermined: number;
  failed_jobs: string[]; cost_usd: number; coverage: number | null; next_recommended: boolean | null;
  sources: SurveySource[]; uncovered: string[]; cancelled: boolean;
}

export interface SurveyPreview {
  id: string; candidates: SurveyCandidate[]; locally_rejected?: number; known_papers: number; triage_calls: number; fulltext_candidates: number;
  extract_calls: number; assess_calls: number; uncovered: string[]; sources: SurveySource[];
  estimated_usd: number | null; estimated_pipeline_usd: number | null; settings: { rounds: number };
}

export interface SurveyStatus { run_id: string; status: "pending" | "done" | "dead"; rounds: SurveyRound[]; last_error: string | null; progress?: SurveyProgress | null }

export type RouteKind = "reviews" | "foundations" | "representatives" | "recent";

export interface GoalLink { goal_id: string; reuse: string; quote: string | null; page: number | null; verified: boolean }

export interface RoutePaper {
  paper_id: string; title: string; published_at: string | null; publication_types: string[];
  topic_citations: number; reading_value: number | null; provisional: boolean | null; goal_links: GoalLink[];
  has_pdf: boolean;
  reading_status?: "queued" | "reading" | "read" | "abandoned" | null;
}

export interface ReadingRoute { topic_id: string; groups: { kind: RouteKind; papers: RoutePaper[] }[]; ungrouped: RoutePaper[]; total: number }

export interface MapGroup { name: string; description: string; paper_ids: string[] }

export interface TopicMapResult { id: string; created_at: string; model: string; groups: MapGroup[]; ungrouped: string[]; warnings: string[] }

export interface MapView {
  topic_id: string; result: TopicMapResult | null; total_papers: number; new_paper_ids: string[];
  ungrouped: string[]; stale: boolean; stale_reasons: string[];
}

export interface MapPreview {
  plan_hash: string; total_papers: number; input_paper_ids: string[]; omitted_paper_ids: string[];
  estimated_usd: number | null; cached_map_id: string | null; warnings: string[];
}

export interface MapStatus { job_key: string; status: "pending" | "done" | "dead"; result: TopicMapResult | null; cost_usd: number; last_error: string | null }

export function money(value: number, ui: UILanguage = getUILanguage()): string {
  const v = MESSAGES[ui].survey.view;
  if (value === 0) return v.moneyZero;
  if (value < 0.01) return v.moneyLess;
  return `$${value.toFixed(2)}`;
}

export const pct = (value: number) => `${(value * 100).toFixed(1)}%`;

export function surveyTotals(rounds: SurveyRound[]) {
  const sum = (pick: (r: SurveyRound) => number) => rounds.reduce((total, r) => total + pick(r), 0);
  return {
    candidates: sum((r) => r.candidates),
    fresh: sum((r) => r.new_papers),
    relevant: sum((r) => r.new_passed),
    cost: Math.round(sum((r) => r.cost_usd) * 1e6) / 1e6,
  };
}

/** 根据最近一轮给出下一步建议；覆盖度只描述已检索来源里的新增，不代表“全了”。 */
export function surveyAdvice(
  rounds: SurveyRound[],
  ui: UILanguage = getUILanguage(),
): { title: string; text: string; covered: boolean } | null {
  const v = MESSAGES[ui].survey.view;
  const last = rounds[rounds.length - 1];
  if (!last) return null;
  if (last.cancelled) {
    return { title: v.adviceCancelledTitle, text: v.adviceCancelledText, covered: false };
  }
  if (last.candidates === 0) {
    return {
      title: v.adviceZeroTitle,
      text: last.number === 1 ? v.adviceZeroFirst : formatMessage(v.adviceZeroLater, { round: last.number }),
      covered: false,
    };
  }
  if (last.coverage === null || last.next_recommended === null) {
    const left = last.undetermined > 0 ? formatMessage(v.adviceUndeterminedLeft, { n: last.undetermined }) : "";
    return { title: v.adviceUndeterminedTitle, text: formatMessage(v.adviceUndeterminedText, { round: last.number, left }), covered: false };
  }
  if (!last.next_recommended) {
    return {
      title: v.adviceLowTitle,
      text: formatMessage(v.adviceLowText, { round: last.number, candidates: last.candidates, relevant: last.new_passed }),
      covered: true,
    };
  }
  return {
    title: v.adviceMoreTitle,
    text: formatMessage(v.adviceMoreText, { round: last.number, relevant: last.new_passed }),
    covered: false,
  };
}

/** 后端的缺口说明带检索方式的内部代号（如 highly_cited），换成可读文案。 */
export function gapText(gap: string, ui: UILanguage = getUILanguage()): string {
  const modes = MESSAGES[ui].survey.receipts.modes as Record<string, string>;
  const v = MESSAGES[ui].survey.view;
  const missing = /^(\w+) 没有启用支持该能力的来源$/.exec(gap);
  if (missing && modes[missing[1]]) return formatMessage(v.gapNoCapableSource, { mode: modes[missing[1]] });
  return gap.replace(/^([\w.-]+)\/(\w+) /, (whole, source: string, mode: string) =>
    modes[mode] ? formatMessage(v.gapSourceMode, { source, mode: modes[mode] }) : whole,
  );
}

export function sourceLabel(s: SurveySource, ui: UILanguage = getUILanguage()): string {
  const modes = MESSAGES[ui].survey.receipts.modes as Record<string, string>;
  return modes[s.mode] ? `${s.source} · ${modes[s.mode]}` : s.source;
}

function emptyReason(preview: SurveyPreview, ui: UILanguage): string {
  const v = MESSAGES[ui].survey.view;
  if (preview.uncovered.some((gap) => gap.includes("没有启用支持该能力的来源"))) return v.emptyNoSources;
  if (preview.uncovered.some((gap) => gap.includes("关键词"))) return v.emptyNoKeywords;
  if (preview.sources.some((s) => s.error)) return v.emptyNetwork;
  return v.emptyGeneric;
}

/** 确认调研前给新手看的说明：找到什么、要调用几次模型、大概花多少钱。 */
export function surveyEstimate(preview: SurveyPreview, ui: UILanguage = getUILanguage()): string[] {
  const v = MESSAGES[ui].survey.view;
  if (preview.candidates.length === 0) return [v.estimateNoCandidates, emptyReason(preview, ui)];
  const known = preview.known_papers > 0 ? formatMessage(v.estimateKnown, { n: preview.known_papers }) : "";
  const sourceCount = new Set(preview.sources.map((s) => s.source)).size;
  const from = preview.sources.length > 0 ? formatMessage(v.estimateFromSources, { n: sourceCount }) : "";
  const lines = [formatMessage(v.estimateCount, { from, n: preview.candidates.length, known })];
  const calls = preview.triage_calls + preview.extract_calls + preview.assess_calls;
  lines.push(calls === 0
    ? v.estimateCallsReuse
    : formatMessage(v.estimateCallsModel, { triage: preview.triage_calls, extract: preview.extract_calls, assess: preview.assess_calls }));
  const total = preview.estimated_pipeline_usd;
  if (total === null) {
    lines.push(v.estimateCostUnknown);
  } else {
    const triage = preview.estimated_usd === null ? "" : formatMessage(v.estimateTriagePart, { amount: money(preview.estimated_usd, ui) });
    const later = preview.settings.rounds > 1 ? v.estimateLaterRounds : "";
    lines.push(formatMessage(v.estimateCostSummary, { total: money(total, ui), triage, later }));
  }
  if (preview.settings.rounds > 1) {
    lines.push(formatMessage(v.estimateMultiRounds, { rounds: preview.settings.rounds }));
  }
  return lines;
}

const ROUTE_ORDER: RouteKind[] = ["reviews", "foundations", "representatives", "recent"];

export function routeGroups<T extends { kind: RouteKind }>(
  groups: T[],
  ui: UILanguage = getUILanguage(),
): (T & { label: string; note: string })[] {
  const routes = MESSAGES[ui].survey.view.route;
  return ROUTE_ORDER.flatMap((kind) => groups.filter((g) => g.kind === kind).map((g) => ({ ...g, ...routes[kind] })));
}

export function jobText(status: "pending" | "done" | "dead", error: string | null, ui: UILanguage = getUILanguage()): string {
  const v = MESSAGES[ui].survey.view;
  if (status === "pending") return v.jobPending;
  if (status === "dead") return formatMessage(v.jobDead, { error: error ?? v.jobDeadUnknown });
  return v.jobDone;
}
