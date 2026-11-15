// 调研结果的来源回执和未覆盖范围：按“来源 × 方式”合并，来源用显示名，错误和配置键换成可读的话（ADR 0015 决定 8）。
// 纯函数，可单测；后端原文的格式见 application/survey_sources.py。

import type { SurveySource } from "./topicView.ts";

const SOURCE_NAMES: Record<string, string> = {
  openalex: "OpenAlex", semantic_scholar: "Semantic Scholar", crossref: "Crossref", arxiv: "arXiv",
  openreview: "OpenReview", pubmed: "PubMed", europe_pmc: "Europe PMC", core: "CORE", zotero: "Zotero",
};

/** 配置里的来源名换成显示名；不认识的原样显示（用户可以自己起名）。 */
export const sourceName = (name: string): string => SOURCE_NAMES[name] ?? name;

const MODE_ORDER = ["reviews", "highly_cited", "recent", "references", "citations"];
const MODE_NAMES: Record<string, string> = {
  reviews: "综述检索", highly_cited: "高被引检索", recent: "近两年检索", references: "参考文献扩展", citations: "被引扩展",
};

export const modeName = (mode: string): string => MODE_NAMES[mode] ?? mode;

const ERROR_REASONS: Record<string, string> = {
  RateLimited: "来源限频",
  SchemaChanged: "来源返回格式异常",
  TransientError: "网络暂时失败",
  Deferred: "来源暂时不可用",
  StillProcessing: "来源还在处理",
  AuthFailed: "密钥无效",
  PermanentError: "来源拒绝了请求",
  NotFound: "来源里找不到",
  InvalidRequest: "请求参数不被来源接受",
};

/** 错误类名（可能带说明）换成可读原因；不认识的不显示类名，只说查询失败。 */
export function errorReason(error: string): string {
  const name = /^\s*([A-Za-z]+)/.exec(error)?.[1] ?? "";
  return ERROR_REASONS[name] ?? "查询失败";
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

function merge(row: ReceiptRow, s: SurveySource): ReceiptRow {
  return {
    ...row,
    queries: row.queries + 1,
    fetched: row.fetched + s.fetched,
    truncated: row.truncated + (s.truncated ? 1 : 0),
    failures: s.error ? addFailure(row.failures, errorReason(s.error)) : row.failures,
  };
}

/** 同一来源、同一方式的多次查询（每篇种子论文一次）合并成一行，按来源分组。 */
export function receiptGroups(sources: SurveySource[]): ReceiptGroup[] {
  const rows = new Map<string, ReceiptRow>();
  for (const s of sources) {
    const key = `${s.source}\u0000${s.mode}`;
    const empty: ReceiptRow = {
      source: s.source, mode: s.mode, label: sourceName(s.source), modeLabel: modeName(s.mode),
      queries: 0, fetched: 0, truncated: 0, failures: [],
    };
    rows.set(key, merge(rows.get(key) ?? empty, s));
  }
  const groups = new Map<string, ReceiptGroup>();
  for (const row of rows.values()) {
    const group = groups.get(row.source) ?? { source: row.source, label: row.label, fetched: 0, rows: [] };
    groups.set(row.source, { ...group, fetched: group.fetched + row.fetched, rows: [...group.rows, row] });
  }
  return [...groups.values()].map((g) => ({ ...g, rows: [...g.rows].sort((a, b) => modeRank(a.mode) - modeRank(b.mode)) }));
}

/** 一行回执的补充说明：查询次数、截断、失败原因；没什么可说时返回空串。 */
export function receiptNote(row: ReceiptRow): string {
  const parts: string[] = [];
  if (row.queries > 1) parts.push(`查询 ${row.queries} 次`);
  if (row.truncated > 0) parts.push(row.queries > 1 ? `${row.truncated} 次结果超过上限，只取了前面一部分` : "结果超过上限，只取了前面一部分");
  for (const f of row.failures) parts.push(row.queries > 1 ? `${f.count} 次失败：${f.reason}` : `失败：${f.reason}`);
  return parts.join("，");
}

/** 每次查询都失败、什么也没取到。 */
export const allFailed = (row: ReceiptRow): boolean =>
  row.fetched === 0 && row.failures.reduce((n, f) => n + f.count, 0) === row.queries;

const where = (source: string, mode: string) => `${sourceName(source)} 的${modeName(mode)}`;

const FIXED: [RegExp, (m: RegExpExecArray) => string][] = [
  [/^最终候选达到 \w+=(\d+)/, (m) => `候选论文超过每轮上限 ${m[1]} 篇，排在后面的这一轮没有处理`],
  [/^种子 DOI 达到 \w+=(\d+)/, (m) => `种子论文超过上限 ${m[1]} 篇，其余的没有用来顺着引用扩展`],
  [/^部分种子 DOI 无效/, () => "部分种子论文的 DOI 格式不对，没有查询它们的引用"],
  [/^未配置非空关键词/, () => "课题还没有检索词，没有做历史检索"],
  [/^配置变化，本轮停止/, () => "课题或模型设置在调研中途改了，这一轮提前停止；重新预览后可以再调研"],
  [/^(\w+) 没有启用支持该能力的来源$/, (m) => `${modeName(m[1])}：现在启用的来源都不支持这项检索`],
  [/^([\w.-]+)\/(\w+) 查询失败：(.+)$/, (m) => `${where(m[1], m[2])}没有完成：${errorReason(m[3])}`],
];

const TRUNCATED = /^([\w.-]+)\/(\w+) 达到来源或调研上限/;

/** 剩下没认出来的原文：把“xxx_limit=20”这类配置键换成“上限 20”。 */
const plain = (gap: string) => gap.replace(/[\w.]*limit=(\d+)/g, "上限 $1");

/**
 * 未覆盖范围换成可读的话并去重。“达到上限”按来源合并成一句，
 * 例如“OpenAlex 的综述检索、高被引检索结果较多，只取了排在前面的部分”。
 */
export function uncoveredLines(gaps: string[]): string[] {
  const truncated = new Map<string, string[]>();
  const lines: string[] = [];
  for (const gap of gaps) {
    const t = TRUNCATED.exec(gap);
    if (t) {
      const modes = truncated.get(t[1]) ?? [];
      if (!modes.includes(t[2])) truncated.set(t[1], [...modes, t[2]]);
      continue;
    }
    const rule = FIXED.map(([re, text]) => { const m = re.exec(gap); return m ? text(m) : null; }).find((x) => x !== null);
    lines.push(rule ?? plain(gap));
  }
  const capped = [...truncated].map(([source, modes]) =>
    `${sourceName(source)} 的${[...modes].sort((a, b) => modeRank(a) - modeRank(b)).map(modeName).join("、")}结果较多，只取了排在前面的部分`);
  return [...new Set([...lines, ...capped])];
}
