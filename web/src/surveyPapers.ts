import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export type PaperState = "queued" | "running" | "done" | "dropped" | "failed" | "waiting";

export interface PaperProgress {
  paper_id: string;
  title: string;
  stage: string;
  state: PaperState;
  note: string | null;
  fulltext_source: string | null;
  score: number | null;
  pdf_missing: boolean;
}

export interface FulltextCount { provider: string; count: number }
export interface Attention { provider: string; message: string; paper_id: string | null; since: string }

const STAGE_KEYS = ["triage", "acquire", "parse", "extract", "assess", "score"] as const;

const CATALOG_PROVIDER_NAMES: Record<string, string> = {
  openaire: "OpenAIRE",
  openalex: "OpenAlex",
  semantic_scholar: "Semantic Scholar",
  arxiv: "arXiv",
  europe_pmc: "Europe PMC",
  zenodo: "Zenodo",
  core: "CORE",
  crossref_tdm: "Crossref TDM",
  instsci: "InstSci",
  zotero: "Zotero",
};

export function providerLabel(name: string, ui: UILanguage = getUILanguage()): string {
  const localized = MESSAGES[ui].survey.papers.providers as Record<string, string>;
  return localized[name] ?? CATALOG_PROVIDER_NAMES[name] ?? name;
}

export type PaperFilter = "all" | "dropped" | "failed" | string;

const PRIORITY: Record<PaperState, number> = { running: 0, waiting: 1, queued: 2, done: 2, failed: 2, dropped: 2 };

function matches(paper: PaperProgress, filter: PaperFilter): boolean {
  if (filter === "all") return true;
  if (filter === "dropped" || filter === "failed") return paper.state === filter;
  return paper.stage === filter && paper.state !== "dropped" && paper.state !== "failed";
}

export function shownPapers(papers: PaperProgress[], filter: PaperFilter): PaperProgress[] {
  return papers.map((paper, order) => ({ paper, order }))
    .filter(({ paper }) => matches(paper, filter))
    .sort((a, b) => PRIORITY[a.paper.state] - PRIORITY[b.paper.state] || a.order - b.order)
    .map(({ paper }) => paper);
}

export function paperFilters(
  papers: PaperProgress[],
  ui: UILanguage = getUILanguage(),
): { key: PaperFilter; label: string; count: number }[] {
  const p = MESSAGES[ui].survey.papers;
  const stageRows = STAGE_KEYS.map((key) => ({ key, label: p.stages[key] }));
  const groups = [...stageRows, { key: "dropped", label: p.filterDropped }, { key: "failed", label: p.filterFailed }]
    .map(({ key, label }) => ({ key, label, count: papers.filter((item) => matches(item, key)).length }))
    .filter((group) => group.count > 0);
  return [{ key: "all", label: p.filterAll, count: papers.length }, ...groups];
}

export type TrailState = "done" | "todo" | PaperState;

export function stageTrail(
  paper: PaperProgress,
  ui: UILanguage = getUILanguage(),
): { stage: string; label: string; state: TrailState }[] {
  const stages = MESSAGES[ui].survey.papers.stages;
  const at = STAGE_KEYS.findIndex((key) => key === paper.stage);
  return STAGE_KEYS.map((key, index) => ({
    stage: key, label: stages[key], state: index < at ? "done" : index === at ? paper.state : "todo",
  }));
}

export function fulltextSegments(
  counts: FulltextCount[],
  ui: UILanguage = getUILanguage(),
): { provider: string; label: string; count: number; share: number }[] {
  const total = counts.reduce((sum, c) => sum + c.count, 0);
  return counts.filter((c) => c.count > 0)
    .sort((a, b) => Number(a.provider === "missing") - Number(b.provider === "missing") || b.count - a.count)
    .map((c) => ({ provider: c.provider, label: providerLabel(c.provider, ui), count: c.count, share: total ? c.count / total : 0 }));
}
