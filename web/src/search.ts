import { paperPageLink } from "./pageLink.ts";
import { paths } from "./routes.ts";
import type { SearchHit } from "./types.ts";

export interface PaletteHit { key: string; group: string; title: string; meta: string; go: string; conceptId: string | null }

const GROUPS: Record<SearchHit["kind"], string> = {
  paper: "论文", fulltext: "全文", note: "笔记", highlight: "高亮", extraction: "提取摘要", qa: "问答", concept: "概念", answer_card: "回答卡片", canvas: "研究台面",
};
const AUTHORS: Record<SearchHit["authorship"], string> = { author: "作者原文", user: "我的记录", model: "模型生成" };
const ORDER: SearchHit["kind"][] = ["paper", "fulltext", "note", "highlight", "extraction", "qa", "concept", "answer_card", "canvas"];

/** 同类结果保持服务端相关性次序；不同类型集中显示，保留出处和原文页码。 */
export function paletteHits(hits: SearchHit[]): PaletteHit[] {
  return ORDER.flatMap((kind) => hits.filter((hit) => hit.kind === kind).map((hit) => ({
    key: `${hit.canvas_id || hit.paper_id}:${hit.kind}:${hit.id}`,
    group: GROUPS[kind],
    title: hit.title,
    meta: [AUTHORS[hit.authorship], hit.page === null ? null : `第 ${hit.page + 1} 页`, hit.text].filter(Boolean).join(" · "),
    go: hit.kind === "canvas" && hit.canvas_id ? paths.canvas(hit.canvas_id) : paperPageLink(hit.paper_id, hit.page),
    conceptId: hit.kind === "concept" ? hit.id : null,
  })));
}
