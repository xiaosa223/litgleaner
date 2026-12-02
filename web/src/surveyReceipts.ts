// 调研结果的来源回执和未覆盖范围：按“来源 × 方式”合并，来源用显示名，错误和配置键换成可读的话（ADR 0015 决定 8）。
// 纯函数，可单测；后端原文的格式见 application/survey_sources.py。

import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { SurveySource } from "./topicView.ts";

const SOURCE_NAMES: Record<string, string> = {
  openalex: "OpenAlex", semantic_scholar: "Semantic Scholar", crossref: "Crossref", arxiv: "arXiv",
  openreview: "OpenReview", pubmed: "PubMed", europe_pmc: "Europe PMC", core: "CORE", zotero: "Zotero",
};

/** 配置里的来源名换成显示名；不认识的原样显示（用户可以自己起名）。 */
export const sourceName = (name: string): string => SOURCE_NAMES[name] ?? name;

const MODE_ORDER = ["reviews", "highly_cited", "recent", "references", "citations"];

export function modeName(mode: string, ui: UILanguage = getUILanguage()): string {
  const modes = MESSAGES[ui].survey.receipts.modes as Record<string, string>;
  return modes[mode] ?? mode;
}

/** 错误类名（可能带说明）换成可读原因；不认识的不显示类名，只说查询失败。 */
export function errorReason(error: string, ui: UILanguage = getUILanguage()): string {
  const errors = MESSAGES[ui].survey.receipts.errors as Record<string, string>;
  const name = /^\s*([A-Za-z]+)/.exec(error)?.[1] ?? "";
  return errors[name] ?? errors.fallback;
}

export interface Failure { reason: string; count: number }

export interface ReceiptRow {
  source: string; mode: string; label: string; modeLabel: string;
  queries: number; fetched: number; truncated: number; failures: Failure[];
}

export interface ReceiptGroup { source: string; label: string; fetched: number; rows: ReceiptRow[] }

const modeRank = (mode: string) => { const i = MODE_ORDER.indexOf(mode); return i < 0 ? MODE_ORDER.length : i; };

function addFailure(failures: Failure[], reason: string): Failure[] {
  const found = failures.find((f) => f.reason === reason);
  return found
    ? failures.map((f) => (f === found ? { ...f, count: f.count + 1 } : f))
    : [...failures, { reason, count: 1 }];
}

function merge(row: ReceiptRow, s: SurveySource, ui: UILanguage): ReceiptRow {
  return {
    ...row,
    queries: row.queries + 1,
    fetched: row.fetched + s.fetched,
    truncated: row.truncated + (s.truncated ? 1 : 0),
    failures: s.error ? addFailure(row.failures, errorReason(s.error, ui)) : row.failures,
  };
}

/** 同一来源、同一方式的多次查询（每篇种子论文一次）合并成一行，按来源分组。 */
export function receiptGroups(sources: SurveySource[], ui: UILanguage = getUILanguage()): ReceiptGroup[] {
  const rows = new Map<string, ReceiptRow>();
  for (const s of sources) {
    const key = `${s.source}\u0000${s.mode}`;
    const empty: ReceiptRow = {
      source: s.source, mode: s.mode, label: sourceName(s.source), modeLabel: modeName(s.mode, ui),
      queries: 0, fetched: 0, truncated: 0, failures: [],
    };
    rows.set(key, merge(rows.get(key) ?? empty, s, ui));
  }
  const groups = new Map<string, ReceiptGroup>();
  for (const row of rows.values()) {
    const group = groups.get(row.source) ?? { source: row.source, label: row.label, fetched: 0, rows: [] };
    groups.set(row.source, { ...group, fetched: group.fetched + row.fetched, rows: [...group.rows, row] });
  }
  return [...groups.values()].map((g) => ({ ...g, rows: [...g.rows].sort((a, b) => modeRank(a.mode) - modeRank(b.mode)) }));
}

/** 一行回执的补充说明：查询次数、截断、失败原因；没什么可说时返回空串。 */
export function receiptNote(row: ReceiptRow, ui: UILanguage = getUILanguage()): string {
  const r = MESSAGES[ui].survey.receipts;
  const parts: string[] = [];
  if (row.queries > 1) parts.push(formatMessage(r.queriesCount, { n: row.queries }));
  if (row.truncated > 0) parts.push(row.queries > 1 ? formatMessage(r.truncatedMulti, { n: row.truncated }) : r.truncatedSingle);
  for (const f of row.failures) {
    parts.push(row.queries > 1 ? formatMessage(r.failedMulti, { n: f.count, reason: f.reason }) : formatMessage(r.failedSingle, { reason: f.reason }));
  }
  return parts.join(r.noteJoiner);
}

/** 每次查询都失败、什么也没取到。 */
export const allFailed = (row: ReceiptRow): boolean =>
  row.fetched === 0 && row.failures.reduce((n, f) => n + f.count, 0) === row.queries;

const where = (source: string, mode: string, ui: UILanguage) =>
  formatMessage(MESSAGES[ui].survey.receipts.sourceModeJoiner, { source: sourceName(source), mode: modeName(mode, ui) });

const FIXED: [RegExp, (m: RegExpExecArray, ui: UILanguage) => string][] = [
  [/^最终候选达到 \w+=(\d+)/, (m, ui) => formatMessage(MESSAGES[ui].survey.receipts.gapCandidatesCap, { n: m[1] })],
  [/^种子 DOI 达到 \w+=(\d+)/, (m, ui) => formatMessage(MESSAGES[ui].survey.receipts.gapSeedsCap, { n: m[1] })],
  [/^部分种子 DOI 无效/, (_m, ui) => MESSAGES[ui].survey.receipts.gapInvalidSeeds],
  [/^未配置非空关键词/, (_m, ui) => MESSAGES[ui].survey.receipts.gapNoTerms],
  [/^配置变化，本轮停止/, (_m, ui) => MESSAGES[ui].survey.receipts.gapConfigChanged],
  [/^(\w+) 没有启用支持该能力的来源$/, (m, ui) => formatMessage(MESSAGES[ui].survey.receipts.gapNoCapableSource, { mode: modeName(m[1], ui) })],
  [/^([\w.-]+)\/(\w+) 查询失败：(.+)$/, (m, ui) => formatMessage(MESSAGES[ui].survey.receipts.gapQueryFailed, { where: where(m[1], m[2], ui), reason: errorReason(m[3], ui) })],
];

const TRUNCATED = /^([\w.-]+)\/(\w+) 达到来源或调研上限/;

/** 剩下没认出来的原文：把“xxx_limit=20”这类配置键换成“上限 20”。 */
const plain = (gap: string, ui: UILanguage) =>
  gap.replace(/[\w.]*limit=(\d+)/g, (_m, n: string) => formatMessage(MESSAGES[ui].survey.receipts.limitKeyReplace, { n }));

/**
 * 未覆盖范围换成可读的话并去重。“达到上限”按来源合并成一句，
 * 例如“OpenAlex 的综述检索、高被引检索结果较多，只取了排在前面的部分”。
 */
export function uncoveredLines(gaps: string[], ui: UILanguage = getUILanguage()): string[] {
  const r = MESSAGES[ui].survey.receipts;
  const truncated = new Map<string, string[]>();
  const lines: string[] = [];
  for (const gap of gaps) {
    const t = TRUNCATED.exec(gap);
    if (t) {
      const modes = truncated.get(t[1]) ?? [];
      if (!modes.includes(t[2])) truncated.set(t[1], [...modes, t[2]]);
      continue;
    }
    const rule = FIXED.map(([re, text]) => { const m = re.exec(gap); return m ? text(m, ui) : null; }).find((x) => x !== null);
    lines.push(rule ?? plain(gap, ui));
  }
  const capped = [...truncated].map(([source, modes]) =>
    formatMessage(r.truncatedGroupSummary, {
      source: sourceName(source),
      modes: [...modes].sort((a, b) => modeRank(a) - modeRank(b)).map((m) => modeName(m, ui)).join(r.modesJoiner),
    }),
  );
  return [...new Set([...lines, ...capped])];
}
