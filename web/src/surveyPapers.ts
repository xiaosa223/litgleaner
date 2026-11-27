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

export const STAGES: { key: string; label: string }[] = [
  { key: "triage", label: "初筛" }, { key: "acquire", label: "取全文" }, { key: "parse", label: "解析" },
  { key: "extract", label: "提炼" }, { key: "assess", label: "评估" }, { key: "score", label: "评分" },
];

const PROVIDERS: Record<string, string> = {
  unpaywall: "开放获取（Unpaywall）", openaire: "OpenAIRE", openalex: "OpenAlex", semantic_scholar: "Semantic Scholar", arxiv: "arXiv",
  europe_pmc: "Europe PMC", zenodo: "Zenodo", core: "CORE", crossref_tdm: "Crossref TDM",
  academic_browser: "拾穗学术浏览器", instsci: "InstSci", zotero: "Zotero", browser: "当前浏览器", user: "你上传的", missing: "无 PDF",
};

export const providerLabel = (name: string): string => PROVIDERS[name] ?? name;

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

export function paperFilters(papers: PaperProgress[]): { key: PaperFilter; label: string; count: number }[] {
  const groups = [...STAGES, { key: "dropped", label: "未通过初筛" }, { key: "failed", label: "失败" }]
    .map(({ key, label }) => ({ key, label, count: papers.filter((p) => matches(p, key)).length }))
    .filter((group) => group.count > 0);
  return [{ key: "all", label: "全部", count: papers.length }, ...groups];
}

export type TrailState = "done" | "todo" | PaperState;

export function stageTrail(paper: PaperProgress): { stage: string; label: string; state: TrailState }[] {
  const at = STAGES.findIndex((s) => s.key === paper.stage);
  return STAGES.map(({ key, label }, index) => ({
    stage: key, label, state: index < at ? "done" : index === at ? paper.state : "todo",
  }));
}

export function fulltextSegments(counts: FulltextCount[]): { provider: string; label: string; count: number; share: number }[] {
  const total = counts.reduce((sum, c) => sum + c.count, 0);
  return counts.filter((c) => c.count > 0)
    .sort((a, b) => Number(a.provider === "missing") - Number(b.provider === "missing") || b.count - a.count)
    .map((c) => ({ provider: c.provider, label: providerLabel(c.provider), count: c.count, share: total ? c.count / total : 0 }));
}
