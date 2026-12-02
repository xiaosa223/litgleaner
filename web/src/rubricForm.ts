import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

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
  changed_total: number;
  tier_counts: { tier: string; before: number; after: number }[];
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

export type WeightTarget = { kind: "dim"; index: number } | { kind: "venue" | "cite"; index: 0 };

function weightItems(draft: RubricUpdateBody): { target: WeightTarget; raw: number }[] {
  const bib = draft.bibliometrics;
  return [
    ...draft.dimensions.map((d, index) => ({ target: { kind: "dim" as const, index }, raw: Math.max(1, d.weight) })),
    ...(bib.venue_impact.enabled ? [{ target: { kind: "venue" as const, index: 0 as const }, raw: Math.max(1, bib.venue_impact.weight) }] : []),
    ...(bib.citation_impact.enabled ? [{ target: { kind: "cite" as const, index: 0 as const }, raw: Math.max(1, bib.citation_impact.weight) }] : []),
  ];
}

function distribute(raws: number[], total: number): number[] {
  const sum = raws.reduce((acc, v) => acc + v, 0);
  const exact = raws.map(v => (v * total) / sum);
  const out = exact.map(v => Math.max(1, Math.floor(v)));
  let remainder = total - out.reduce((acc, v) => acc + v, 0);
  const order = exact.map((v, i) => [v - Math.floor(v), i] as const).sort((a, b) => b[0] - a[0]).map(([, i]) => i);
  for (let k = 0; remainder > 0; k = (k + 1) % out.length, remainder -= 1) out[order[k]] += 1;
  for (let k = out.length - 1; remainder < 0 && k >= 0; k -= 1) {
    const take = Math.min(out[order[k]] - 1, -remainder);
    out[order[k]] -= take;
    remainder += take;
  }
  return out;
}

function withWeights(draft: RubricUpdateBody, items: { target: WeightTarget }[], weights: number[]): RubricUpdateBody {
  const dims = draft.dimensions.map(d => ({ ...d }));
  let venue = draft.bibliometrics.venue_impact.weight;
  let cite = draft.bibliometrics.citation_impact.weight;
  items.forEach(({ target }, pos) => {
    if (target.kind === "dim") dims[target.index].weight = weights[pos];
    else if (target.kind === "venue") venue = weights[pos];
    else cite = weights[pos];
  });
  return {
    ...draft,
    dimensions: dims,
    bibliometrics: {
      venue_impact: { ...draft.bibliometrics.venue_impact, weight: venue },
      citation_impact: { ...draft.bibliometrics.citation_impact, weight: cite },
    },
  };
}

/** 增删维度、开关文献计量项后按比例折算回 100；合计已是 100 时不变。 */
export function normalizeWeights(draft: RubricUpdateBody): RubricUpdateBody {
  const items = weightItems(draft);
  if (items.length === 0 || totalWeight(draft) === 100) return draft;
  return withWeights(draft, items, distribute(items.map(item => item.raw), 100));
}

const sameTarget = (a: WeightTarget, b: WeightTarget) => a.kind === b.kind && a.index === b.index;

/** 调一项权重时，其余启用项按原比例让出或补足，合计保持 100。 */
export function rebalanceWeight(draft: RubricUpdateBody, target: WeightTarget, value: number): RubricUpdateBody {
  const items = weightItems(draft);
  const position = items.findIndex(item => sameTarget(item.target, target));
  if (position < 0) return draft;
  if (items.length === 1) return withWeights(draft, items, [100]);
  const fixed = Math.min(100 - (items.length - 1), Math.max(1, Math.round(value)));
  const others = items.filter((_, i) => i !== position);
  const shares = distribute(others.map(item => item.raw), 100 - fixed);
  const weights = items.map((_, i) => (i === position ? fixed : shares[i < position ? i : i - 1]));
  return withWeights(draft, items, weights);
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

export function validateRubricDraft(draft: RubricUpdateBody, ui: UILanguage = getUILanguage()): string | null {
  const r = MESSAGES[ui].topicRubric;
  if (draft.dimensions.length === 0) return r.validateNeedOneDim;
  const seen = new Set<string>();
  for (const dim of draft.dimensions) {
    if (!KEY_RE.test(dim.key)) return formatMessage(r.validateDimKeyInvalid, { key: dim.key });
    if (seen.has(dim.key)) return formatMessage(r.validateDimKeyDup, { key: dim.key });
    seen.add(dim.key);
    if (!dim.label.trim() || !dim.question.trim()) return formatMessage(r.validateDimEmptyFields, { name: dim.label || dim.key });
    if (!Number.isInteger(dim.weight) || dim.weight <= 0) return formatMessage(r.validateDimWeightInt, { label: dim.label });
  }
  const exSeen = new Set<string>();
  for (const rule of draft.exclusions) {
    if (!KEY_RE.test(rule.key)) return formatMessage(r.validateExKeyInvalid, { key: rule.key });
    if (exSeen.has(rule.key)) return formatMessage(r.validateExKeyDup, { key: rule.key });
    exSeen.add(rule.key);
    if (!rule.label.trim() || !rule.condition.trim()) return r.validateExEmptyFields;
  }
  if (draft.bibliometrics.venue_impact.enabled && draft.bibliometrics.venue_impact.weight <= 0) {
    return r.validateVenueWeightZero;
  }
  if (draft.bibliometrics.citation_impact.enabled && draft.bibliometrics.citation_impact.weight <= 0) {
    return r.validateCiteWeightZero;
  }
  const sum = totalWeight(draft);
  if (sum !== 100) return formatMessage(r.validateWeightSum, { sum });
  const fulltextOnly = new Set(draft.dimensions.filter((d) => d.requires_fulltext).map((d) => d.key));
  for (const gate of draft.gates) {
    if (!seen.has(gate.dimension)) return formatMessage(r.validateGateMissingDim, { dimension: gate.dimension });
    if (fulltextOnly.has(gate.dimension)) {
      const label = draft.dimensions.find((d) => d.key === gate.dimension)?.label ?? gate.dimension;
      return formatMessage(r.validateGateFulltextDim, { label });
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
