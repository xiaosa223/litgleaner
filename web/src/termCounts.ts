// 检索词命中篇数（第 7.2 节）：近一年在来源里能搜到多少篇，帮助判断太宽或太窄。纯函数，可单测。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import { splitList } from "./topicQuery.ts";

export interface TermHits { term: string; hits: number | null; error: string | null }
export interface TermCounts { source: string; since: string; until: string; counts: TermHits[] }
export interface CountBody { include: { term: string; synonyms: string[] }[]; exclude: string[] }

interface Row { term: string; synonyms: string }
interface Terms { include: Row[]; exclude: string[] }

const norm = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();

/** 一行检索词连同同义词的指纹；改了任何一个，旧篇数就不再对应 */
export const rowKey = (row: Row) => [norm(row.term), ...splitList(row.synonyms).map(norm)].join("|");

export function countBody(editor: Terms): CountBody | null {
  const include = editor.include
    .filter((row) => row.term.trim())
    .map((row) => ({ term: row.term.trim(), synonyms: splitList(row.synonyms) }));
  if (include.length === 0) return null;
  return { include, exclude: editor.exclude.map((t) => t.trim()).filter(Boolean) };
}

const MAX_TERM = 120; // 与服务端一致（server/topic_drafts.py）

/** 有词超过服务端的长度上限：本地拦下，给出能照着改的话 */
export const tooLong = (editor: Terms) =>
  [...editor.include.flatMap((row) => [row.term, ...splitList(row.synonyms)]), ...editor.exclude].some((t) => t.trim().length > MAX_TERM);

export const countFor = (counted: Map<string, TermHits>, row: Row) => counted.get(rowKey(row)) ?? null;

// 粗略的经验线：日常跟踪会把这些论文送去初筛，太宽意味着更多费用和噪声
const NARROW = 50;
const BROAD = 20_000;

export function hitsText(item: TermHits, ui: UILanguage = getUILanguage()): string {
  const q = MESSAGES[ui].topicQuery;
  if (item.hits === null) return q.hitsUnavailable;
  if (item.hits === 0) return q.hitsZero;
  const count = item.hits.toLocaleString("en-US");
  const daily = Math.round(item.hits / 365);
  if (item.hits < NARROW) return formatMessage(q.hitsNarrow, { count });
  const perDay = daily >= 1 ? formatMessage(q.hitsPerDay, { daily: daily.toLocaleString("en-US") }) : "";
  if (item.hits > BROAD) return formatMessage(q.hitsBroad, { count, perDay });
  return formatMessage(q.hitsNormal, { count, perDay });
}
