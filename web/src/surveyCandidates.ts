export interface CandidateMatch { kind: "anchor" | "cites_anchor" | "term"; terms: string[] }

export interface SurveyCandidate {
  key: string;
  record: { title: string; published_at?: string | null; venue?: string | null };
  match?: CandidateMatch | null;
}

export interface CandidateGroup { key: string; label: string; titles: string[] }

const KIND_ORDER: Record<string, number> = { anchor: 0, cites_anchor: 1, term: 2, unknown: 3 };

function describe(match: CandidateMatch | null | undefined): { key: string; label: string; kind: string } {
  if (!match) return { key: "unknown", label: "候选论文", kind: "unknown" };
  if (match.kind === "cites_anchor") return { key: "cites_anchor", label: "引用了锚点论文", kind: match.kind };
  const names = match.terms.join("、");
  if (match.kind === "anchor") return { key: `anchor:${names}`, label: `标题或摘要里出现必须词 ${names}`, kind: match.kind };
  return { key: `term:${names}`, label: `标题或摘要里出现 ${names}`, kind: match.kind };
}

const year = (date: string | null | undefined) => (date ? date.slice(0, 4) : null);

export function candidateGroups(candidates: readonly SurveyCandidate[]): CandidateGroup[] {
  const groups = new Map<string, CandidateGroup & { kind: string }>();
  for (const candidate of candidates) {
    const { key, label, kind } = describe(candidate.match);
    const group = groups.get(key) ?? { key, label, kind, titles: [] };
    const published = year(candidate.record.published_at);
    group.titles.push(published ? `${candidate.record.title}（${published}）` : candidate.record.title);
    groups.set(key, group);
  }
  return [...groups.values()]
    .sort((a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || b.titles.length - a.titles.length)
    .map(({ key, label, titles }) => ({ key, label, titles }));
}

export function unanchored(candidates: readonly SurveyCandidate[]): boolean {
  return candidates.length > 0 && candidates.every((candidate) => candidate.match?.kind === "term");
}

export function rejectedNote(rejected: number): string | null {
  return rejected > 0 ? `另有 ${rejected} 篇取回后没有通过本地的检索词过滤，已排除，不会调用模型。` : null;
}
