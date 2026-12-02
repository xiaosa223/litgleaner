import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export interface CandidateMatch { kind: "anchor" | "cites_anchor" | "term"; terms: string[] }

export interface SurveyCandidate {
  key: string;
  record: { title: string; published_at?: string | null; venue?: string | null };
  match?: CandidateMatch | null;
}

export interface CandidateGroup { key: string; label: string; titles: string[] }

const KIND_ORDER: Record<string, number> = { anchor: 0, cites_anchor: 1, term: 2, unknown: 3 };

function describe(
  match: CandidateMatch | null | undefined,
  ui: UILanguage,
): { key: string; label: string; kind: string } {
  const c = MESSAGES[ui].survey.candidates;
  if (!match) return { key: "unknown", label: c.unknown, kind: "unknown" };
  if (match.kind === "cites_anchor") return { key: "cites_anchor", label: c.citesAnchor, kind: match.kind };
  const names = match.terms.join(c.joiner);
  if (match.kind === "anchor") {
    return { key: `anchor:${names}`, label: formatMessage(c.anchorMatched, { names }), kind: match.kind };
  }
  return { key: `term:${names}`, label: formatMessage(c.termMatched, { names }), kind: match.kind };
}

const year = (date: string | null | undefined) => (date ? date.slice(0, 4) : null);

export function candidateGroups(
  candidates: readonly SurveyCandidate[],
  ui: UILanguage = getUILanguage(),
): CandidateGroup[] {
  const c = MESSAGES[ui].survey.candidates;
  const groups = new Map<string, CandidateGroup & { kind: string }>();
  for (const candidate of candidates) {
    const { key, label, kind } = describe(candidate.match, ui);
    const group = groups.get(key) ?? { key, label, kind, titles: [] };
    const published = year(candidate.record.published_at);
    group.titles.push(published ? formatMessage(c.yearWrap, { title: candidate.record.title, year: published }) : candidate.record.title);
    groups.set(key, group);
  }
  return [...groups.values()]
    .sort((a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || b.titles.length - a.titles.length)
    .map(({ key, label, titles }) => ({ key, label, titles }));
}

export function unanchored(candidates: readonly SurveyCandidate[]): boolean {
  return candidates.length > 0 && candidates.every((candidate) => candidate.match?.kind === "term");
}

export function rejectedNote(rejected: number, ui: UILanguage = getUILanguage()): string | null {
  return rejected > 0 ? formatMessage(MESSAGES[ui].survey.candidates.rejectedNote, { n: rejected }) : null;
}
