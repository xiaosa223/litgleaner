export type PreprintPolicy = "exempt" | "baseline" | "reject";

export interface DimensionSpec {
  key: string;
  label: string;
  weight: number;
  requires_fulltext: boolean;
  question: string;
  anchors: Record<string, string>;
}

export interface ExclusionRuleSpec {
  key: string;
  label: string;
  condition: string;
  requires_fulltext: boolean;
}

export interface VenueImpactSpec {
  enabled: boolean;
  weight: number;
  preprint_policy: PreprintPolicy;
  min_impact_factor: number | null;
  allowed_tiers: string[];
}

export interface CitationImpactSpec {
  enabled: boolean;
  weight: number;
  grace_days: number;
  use_topic_citations: boolean;
  min_citations_after_years: [number, number] | null;
}

export interface BibliometricsSpec {
  venue_impact: VenueImpactSpec;
  citation_impact: CitationImpactSpec;
}

export interface GateSpec {
  dimension: string;
  min_level: number;
}

export interface TierSpec {
  key: string;
  label: string;
  min_score: number;
}

export interface ProvisionalSpec {
  tier: string;
  min_score: number;
}

export interface RubricDefinition {
  schema_version: 1 | 2;
  id: string;
  metric: { key: string; label: string; range: [0, 100] };
  levels: { min: 0; max: number };
  dimensions: DimensionSpec[];
  gates: GateSpec[];
  tiers: TierSpec[];
  provisional: ProvisionalSpec;
  exclusions?: ExclusionRuleSpec[];
  bibliometrics?: BibliometricsSpec | null;
}

export interface RubricPresetView {
  id: string;
  name: string;
  summary: string;
  rubric: RubricDefinition;
}

export interface RubricCatalogView {
  dimension_pool: DimensionSpec[];
  presets: RubricPresetView[];
  venue_count: number;
}

export interface ReassessPreview {
  papers: number;
  estimated_usd: number | null;
}

export interface TopicRubricView {
  topic_id: string;
  rubric: RubricDefinition;
  shared_with: string[];
  reassess: ReassessPreview;
  venue_count: number;
}

export interface RubricUpdateBody {
  levels_max: number;
  dimensions: DimensionSpec[];
  gates: GateSpec[];
  tiers: TierSpec[];
  provisional: ProvisionalSpec;
  exclusions: ExclusionRuleSpec[];
  bibliometrics: BibliometricsSpec;
}

export interface SavedTopicRubric {
  view: TopicRubricView;
  semantic_changed: boolean;
  policy_changed: boolean;
  rescored: number;
}

export interface RankingPreview {
  state: "ready" | "reassessment_required";
  comparable: number;
  missing: number;
  rows: {
    paper_id: string; title: string; before_rank: number; after_rank: number;
    before_score: number; after_score: number; before_tier: string; after_tier: string;
    changed_levels: Record<string, number>;
  }[];
}

export interface VenueEntryView {
  name: string | null;
  issn: string | null;
  aliases: string[];
  tier: string | null;
  impact_factor: number | null;
  publisher: string | null;
  indexes: string[];
  metrics: {
    system: string; year: number; subject: string | null; source: string;
    tier: string | null; impact_factor: number | null;
  }[];
}

export interface VenueCatalogView {
  total: number;
  entries: VenueEntryView[];
}

export interface VenueImportResult {
  imported: number;
  total: number;
  rescored: number;
  view: VenueCatalogView;
}

export function defaultBibliometrics(): BibliometricsSpec {
  return {
    venue_impact: {
      enabled: false,
      weight: 0,
      preprint_policy: "exempt",
      min_impact_factor: null,
      allowed_tiers: [],
    },
    citation_impact: {
      enabled: false,
      weight: 0,
      grace_days: 180,
      use_topic_citations: true,
      min_citations_after_years: null,
    },
  };
}

export function toUpdateBody(rubric: RubricDefinition): RubricUpdateBody {
  const bib = rubric.bibliometrics ?? defaultBibliometrics();
  return {
    levels_max: rubric.levels.max,
    dimensions: rubric.dimensions.map((d) => ({ ...d, anchors: { ...d.anchors } })),
    gates: rubric.gates.map((g) => ({ ...g })),
    tiers: rubric.tiers.map((t) => ({ ...t })),
    provisional: { ...rubric.provisional },
    exclusions: (rubric.exclusions ?? []).map((e) => ({ ...e })),
    bibliometrics: {
      venue_impact: {
        ...bib.venue_impact,
        allowed_tiers: [...bib.venue_impact.allowed_tiers],
      },
      citation_impact: {
        ...bib.citation_impact,
        min_citations_after_years: bib.citation_impact.min_citations_after_years
          ? [...bib.citation_impact.min_citations_after_years]
          : null,
      },
    },
  };
}

export function totalWeight(draft: RubricUpdateBody): number {
  const dimSum = draft.dimensions.reduce((acc, item) => acc + (Number.isFinite(item.weight) ? item.weight : 0), 0);
  const venueWeight = draft.bibliometrics.venue_impact.enabled ? draft.bibliometrics.venue_impact.weight : 0;
  const citeWeight = draft.bibliometrics.citation_impact.enabled ? draft.bibliometrics.citation_impact.weight : 0;
  return dimSum + venueWeight + citeWeight;
}

export function normalizeWeights(draft: RubricUpdateBody): RubricUpdateBody {
  const venueOn = draft.bibliometrics.venue_impact.enabled && draft.bibliometrics.venue_impact.weight > 0;
  const citeOn = draft.bibliometrics.citation_impact.enabled && draft.bibliometrics.citation_impact.weight > 0;
  const items: { kind: "dim" | "venue" | "cite"; index: number; raw: number }[] = [
    ...draft.dimensions.map((d, index) => ({ kind: "dim" as const, index, raw: Math.max(1, d.weight) })),
    ...(venueOn ? [{ kind: "venue" as const, index: 0, raw: Math.max(1, draft.bibliometrics.venue_impact.weight) }] : []),
    ...(citeOn ? [{ kind: "cite" as const, index: 0, raw: Math.max(1, draft.bibliometrics.citation_impact.weight) }] : []),
  ];
  if (items.length === 0) return draft;
  const sum = items.reduce((acc, item) => acc + item.raw, 0);
  const scaled = items.map((item) => Math.max(1, Math.floor((item.raw * 100) / sum)));
  let remainder = 100 - scaled.reduce((acc, v) => acc + v, 0);
  for (let i = 0; remainder > 0; i = (i + 1) % scaled.length) {
    scaled[i] += 1;
    remainder -= 1;
  }
  while (remainder < 0) {
    const idx = scaled.findIndex((v) => v > 1);
    if (idx < 0) break;
    scaled[idx] -= 1;
    remainder += 1;
  }
  const nextDims = draft.dimensions.map((d) => ({ ...d }));
  let nextVenue = draft.bibliometrics.venue_impact.enabled ? draft.bibliometrics.venue_impact.weight : 0;
  let nextCite = draft.bibliometrics.citation_impact.enabled ? draft.bibliometrics.citation_impact.weight : 0;
  items.forEach((item, pos) => {
    if (item.kind === "dim") nextDims[item.index].weight = scaled[pos];
    else if (item.kind === "venue") nextVenue = scaled[pos];
    else nextCite = scaled[pos];
  });
  return {
    ...draft,
    dimensions: nextDims,
    bibliometrics: {
      venue_impact: { ...draft.bibliometrics.venue_impact, weight: nextVenue },
      citation_impact: { ...draft.bibliometrics.citation_impact, weight: nextCite },
    },
  };
}

const KEY_RE = /^[a-z][a-z0-9_]{0,39}$/;

export function slugifyKey(prefix: string, existing: Iterable<string>): string {
  const used = new Set(existing);
  for (let n = 1; n <= 99; n += 1) {
    const candidate = `${prefix}_${n}`;
    if (!used.has(candidate)) return candidate;
  }
  return `${prefix}_custom`;
}

export function validateRubricDraft(draft: RubricUpdateBody): string | null {
  if (draft.dimensions.length === 0) return "至少保留一个 AI 评审维度。";
  const seen = new Set<string>();
  for (const dim of draft.dimensions) {
    if (!KEY_RE.test(dim.key)) return `维度标识“${dim.key}”只能包含小写字母、数字和下划线，且以字母开头。`;
    if (seen.has(dim.key)) return `维度标识“${dim.key}”重复了。`;
    seen.add(dim.key);
    if (!dim.label.trim() || !dim.question.trim()) return `请填写维度“${dim.label || dim.key}”的名称和评判问题。`;
    if (!Number.isInteger(dim.weight) || dim.weight <= 0) return `维度“${dim.label}”的权重必须是正整数。`;
  }
  const exSeen = new Set<string>();
  for (const rule of draft.exclusions) {
    if (!KEY_RE.test(rule.key)) return `排除项标识“${rule.key}”格式无效。`;
    if (exSeen.has(rule.key)) return `排除项标识“${rule.key}”重复了。`;
    exSeen.add(rule.key);
    if (!rule.label.trim() || !rule.condition.trim()) return "硬性排除项的名称与触发条件不能为空。";
  }
  if (draft.bibliometrics.venue_impact.enabled && draft.bibliometrics.venue_impact.weight <= 0) {
    return "开启“期刊/会议影响力”后，请分配大于 0 的权重（或关闭该维度，仅用下方硬门槛）。";
  }
  if (draft.bibliometrics.citation_impact.enabled && draft.bibliometrics.citation_impact.weight <= 0) {
    return "开启“被引影响力”后，请分配大于 0 的权重（或关闭该维度，仅用下方硬门槛）。";
  }
  const sum = totalWeight(draft);
  if (sum !== 100) return `各项启用权重之和必须为 100（当前为 ${sum}），可点“一键凑齐 100%”自动按比例折算。`;
  const fulltextOnly = new Set(draft.dimensions.filter((d) => d.requires_fulltext).map((d) => d.key));
  for (const gate of draft.gates) {
    if (!seen.has(gate.dimension)) return `最低分门槛引用了不存在的维度：${gate.dimension}`;
    if (fulltextOnly.has(gate.dimension)) {
      const label = draft.dimensions.find((d) => d.key === gate.dimension)?.label ?? gate.dimension;
      return `“${label}”被设为“需要全文才能评”，不能同时作为一票否决门槛，否则摘要阶段的论文会全部被挡掉。`;
    }
  }
  return null;
}

export function semanticWillChange(before: RubricDefinition, draft: RubricUpdateBody): boolean {
  if (before.levels.max !== draft.levels_max) return true;
  if (before.dimensions.length !== draft.dimensions.length) return true;
  for (let i = 0; i < before.dimensions.length; i += 1) {
    const a = before.dimensions[i];
    const b = draft.dimensions[i];
    if (
      a.key !== b.key ||
      a.requires_fulltext !== b.requires_fulltext ||
      a.question.trim() !== b.question.trim() ||
      JSON.stringify(a.anchors) !== JSON.stringify(b.anchors)
    ) {
      return true;
    }
  }
  const prevEx = before.exclusions ?? [];
  if (prevEx.length !== draft.exclusions.length) return true;
  for (let i = 0; i < prevEx.length; i += 1) {
    const a = prevEx[i];
    const b = draft.exclusions[i];
    if (a.key !== b.key || a.condition.trim() !== b.condition.trim() || a.requires_fulltext !== b.requires_fulltext) {
      return true;
    }
  }
  return false;
}

export function rubricChangeKind(before: RubricDefinition, draft: RubricUpdateBody): "semantic" | "policy" | null {
  if (JSON.stringify(toUpdateBody(before)) === JSON.stringify(draft)) return null;
  return semanticWillChange(before, draft) ? "semantic" : "policy";
}
