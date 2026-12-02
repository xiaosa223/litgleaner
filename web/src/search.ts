import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import { paperPageLink } from "./pageLink.ts";
import { paths } from "./routes.ts";
import type { SearchHit } from "./types.ts";

export interface PaletteHit { key: string; group: string; title: string; meta: string; go: string; conceptId: string | null }

const ORDER: SearchHit["kind"][] = ["paper", "fulltext", "note", "highlight", "extraction", "qa", "concept", "answer_card", "canvas"];

/** 同类结果保持服务端相关性次序；不同类型集中显示，保留出处和原文页码。 */
export function paletteHits(hits: SearchHit[], ui: UILanguage = getUILanguage()): PaletteHit[] {
  const m = MESSAGES[ui];
  return ORDER.flatMap((kind) => hits.filter((hit) => hit.kind === kind).map((hit) => ({
    key: `${hit.canvas_id || hit.paper_id}:${hit.kind}:${hit.id}`,
    group: m.nav.hitGroups[kind],
    title: hit.title,
    meta: [
      m.nav.hitAuthorship[hit.authorship],
      hit.page === null ? null : formatMessage(m.common.pageNumber, { n: hit.page + 1 }),
      hit.text,
    ].filter(Boolean).join(" · "),
    go: hit.kind === "canvas" && hit.canvas_id ? paths.canvas(hit.canvas_id) : paperPageLink(hit.paper_id, hit.page),
    conceptId: hit.kind === "concept" ? hit.id : null,
  })));
}
