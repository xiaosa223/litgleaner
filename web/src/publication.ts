import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { PublicationView } from "./types";

type Metric = PublicationView["metrics"][number];

function latestBySystem(metrics: readonly Metric[]): Metric[] {
  const latest = new Map<string, Metric>();
  for (const metric of metrics) {
    const current = latest.get(metric.system);
    if (!current || metric.year > current.year) latest.set(metric.system, metric);
  }
  return [...latest.values()];
}

/** 卡片上一眼可见的分量信息：各体系最近年份的分区、影响因子、收录。开放的篇均被引不算影响因子，只放在详情里。 */
export function publicationBadges(info: PublicationView | null | undefined, ui: UILanguage = getUILanguage()): string[] {
  if (!info) return [];
  const pub = MESSAGES[ui].publication;
  const metrics = latestBySystem(info.metrics ?? []);
  const tiers = metrics.filter(m => m.tier).map(m => `${m.system} ${m.tier}`);
  const factor = metrics.find(m => m.impact_factor !== null)?.impact_factor ?? info.impact_factor;
  const legacyTier = tiers.length === 0 && info.tier ? [info.tier] : [];
  const open = info.open;
  const openIndexes = [
    ...(open?.is_in_doaj ? ["DOAJ"] : []),
    ...(open?.is_core && !info.indexes.length && !tiers.length ? [pub.openAlexCore] : []),
  ];
  return [
    ...tiers,
    ...legacyTier,
    ...(factor !== null && factor !== undefined ? [formatMessage(pub.impactFactor, { factor })] : []),
    ...info.indexes,
    ...openIndexes.filter(item => !info.indexes.includes(item)),
  ];
}
