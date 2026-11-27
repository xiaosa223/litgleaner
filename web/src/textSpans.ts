export interface InteractiveTerm {
  term: string;
  conceptId: string;
}

export type TextSpan =
  | { kind: "plain"; text: string }
  | { kind: "term"; text: string; conceptId: string }
  | { kind: "citation"; text: string; ref: string };

const ASCII_TERM = /^[A-Za-z0-9\s\-+./()]+$/;
const WORD_CHAR = /[A-Za-z0-9_]/;

function isWordBoundary(source: string, start: number, end: number): boolean {
  const before = start > 0 ? source[start - 1] : "";
  const after = end < source.length ? source[end] : "";
  return !WORD_CHAR.test(before) && !WORD_CHAR.test(after);
}

interface Match {
  start: number;
  end: number;
  spans: TextSpan[];
}

function collectCitationMatches(segment: string, citations: ReadonlySet<string>): Match[] {
  if (citations.size === 0) return [];
  const matches: Match[] = [];
  const re = /\[([0-9]+(?:\s*,\s*[0-9]+)*)\]/g;
  for (const hit of segment.matchAll(re)) {
    const start = hit.index ?? 0;
    const raw = hit[0];
    const parts = hit[1].split(",");
    const refs = parts.map((p) => p.trim());
    if (!refs.some((ref) => citations.has(ref))) continue;
    const spans: TextSpan[] = [{ kind: "plain", text: "[" }];
    parts.forEach((part, idx) => {
      if (idx > 0) spans.push({ kind: "plain", text: "," });
      const lead = part.match(/^\s*/)?.[0] ?? "";
      const trail = part.match(/\s*$/)?.[0] ?? "";
      const num = part.trim();
      if (lead) spans.push({ kind: "plain", text: lead });
      if (citations.has(num)) spans.push({ kind: "citation", text: num, ref: num });
      else spans.push({ kind: "plain", text: num });
      if (trail) spans.push({ kind: "plain", text: trail });
    });
    spans.push({ kind: "plain", text: "]" });
    matches.push({ start, end: start + raw.length, spans });
  }
  return matches;
}

function collectTermMatches(segment: string, terms: readonly InteractiveTerm[]): Match[] {
  if (terms.length === 0) return [];
  const sorted = [...terms]
    .filter((entry) => entry.term.trim().length >= 2)
    .sort((a, b) => b.term.trim().length - a.term.trim().length);
  const lower = segment.toLowerCase();
  const matches: Match[] = [];
  for (const entry of sorted) {
    const clean = entry.term.trim();
    const target = clean.toLowerCase();
    const ascii = ASCII_TERM.test(clean);
    let from = 0;
    while (from <= lower.length - target.length) {
      const idx = lower.indexOf(target, from);
      if (idx < 0) break;
      const end = idx + target.length;
      if (!ascii || isWordBoundary(segment, idx, end)) {
        matches.push({ start: idx, end, spans: [{ kind: "term", text: segment.slice(idx, end), conceptId: entry.conceptId }] });
      }
      from = end;
    }
  }
  return matches;
}

export function splitTextWithInteractive(
  segment: string,
  terms: readonly InteractiveTerm[] = [],
  citations: ReadonlySet<string> = new Set(),
): TextSpan[] {
  if (!segment || (terms.length === 0 && citations.size === 0)) {
    return segment ? [{ kind: "plain", text: segment }] : [];
  }
  const all = [...collectCitationMatches(segment, citations), ...collectTermMatches(segment, terms)].sort(
    (a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start),
  );
  const out: TextSpan[] = [];
  let pos = 0;
  for (const hit of all) {
    if (hit.start < pos) continue;
    if (hit.start > pos) out.push({ kind: "plain", text: segment.slice(pos, hit.start) });
    out.push(...hit.spans);
    pos = hit.end;
  }
  if (pos < segment.length) out.push({ kind: "plain", text: segment.slice(pos) });
  return out;
}
