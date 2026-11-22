import assert from "node:assert/strict";
import { test } from "node:test";
import { borderPoint, chainOf, freeSpot, incident, inside, outline, paperName, shortTitle } from "./graph.ts";
import type { CanvasEdge, CanvasNode, EdgeType } from "./types.ts";

const node = (id: string, kind: CanvasNode["kind"], extra: Partial<CanvasNode> = {}): CanvasNode => ({
  id, canvas_id: "c", kind, x: 0, y: 0, w: null, h: null, paper_id: null, label: null, quote: null, page: null, bbox: null,
  excerpt_source: null, text: null, tag: null, resolved: false, change_mind: null, decided_at: null, name: null,
  created_at: "t", updated_at: "t", ...extra,
});
const edge = (id: string, source: string, target: string, type: EdgeType = "support"): CanvasEdge => ({
  id, canvas_id: "c", source_id: source, target_id: target, type, reason: null, answered: false, created_at: "t", updated_at: "t",
});

test("推理链包含上游和下游，不越过无关分支", () => {
  const edges = [edge("1", "a", "b"), edge("2", "b", "c"), edge("3", "x", "y")];
  const chain = chainOf("b", edges);
  assert.deepEqual([...chain.nodes].sort(), ["a", "b", "c"]);
  assert.deepEqual([...chain.edges].sort(), ["1", "2"]);
});

test("无向关系两头都能走到，环不会死循环", () => {
  const edges = [edge("1", "a", "b", "related"), edge("2", "b", "a"), edge("3", "c", "a", "contrast")];
  const chain = chainOf("b", edges);
  assert.deepEqual([...chain.nodes].sort(), ["a", "b", "c"]);
});

test("直接相连只取一层", () => {
  const edges = [edge("1", "a", "b"), edge("2", "b", "c"), edge("3", "c", "d")];
  assert.deepEqual([...incident("b", edges).edges].sort(), ["1", "2"]);
});

test("大纲以结论为根展开依据，重复出现的卡片标记为重复", () => {
  const nodes = [
    node("p", "paper", { paper_id: "P" }), node("x", "excerpt", { quote: "q" }),
    node("i", "note", { tag: "idea", text: "想法" }), node("c", "note", { tag: "conclusion", text: "结论" }),
    node("lone", "note", { tag: "idea", text: "孤立" }), node("f", "frame", { name: "区" }),
  ];
  const edges = [edge("1", "x", "i"), edge("2", "i", "c"), edge("3", "p", "c"), edge("4", "c", "i", "related")];
  const result = outline(nodes, edges);
  assert.equal(result.roots.length, 1);
  const root = result.roots[0];
  assert.equal(root.node.id, "c");
  assert.deepEqual(root.children.map((item) => item.node.id).sort(), ["i", "i", "p"].sort());
  const viaSupport = root.children.find((item) => item.node.id === "i" && item.via?.id === "2");
  assert.equal(viaSupport?.children[0].node.id, "x");
  assert.deepEqual(result.rest.map((n) => n.id), ["lone"]);
});

test("论文短名：有自定义短名用短名，否则取标题冒号前", () => {
  const papers = new Map([["P", { paper_id: "P", title: "PIWich: Enhancing Quadrotor", year: null, venue: null, authors: [], reading_status: null, has_pdf: false, abstract: null }]]);
  assert.equal(paperName({ label: null, paper_id: "P" }, papers), "PIWich");
  assert.equal(paperName({ label: "物理先验", paper_id: "P" }, papers), "物理先验");
  assert.equal(shortTitle("A".repeat(30), 10), "AAAAAAAAA…");
});

test("连线端点落在卡片边界外侧", () => {
  const point = borderPoint({ x: 0, y: 0, w: 100, h: 50 }, { x: 300, y: 25 }, 6);
  assert.deepEqual(point, { x: 106, y: 25 });
});

test("卡片中心落在区域里才算在区域内", () => {
  const frame = { x: 0, y: 0, w: 200, h: 200 };
  assert.equal(inside(frame, { x: 150, y: 150, w: 40, h: 40 }), true);
  assert.equal(inside(frame, { x: 190, y: 190, w: 40, h: 40 }), false);
});

test("新卡片避开相交的卡片，依次往右、再换行", () => {
  const size = { w: 200, h: 100 };
  assert.deepEqual(freeSpot([], { x: 5, y: 5 }, size), { x: 5, y: 5 });
  assert.deepEqual(freeSpot([{ x: 0, y: 0, kind: "note" }], { x: 0, y: 0 }, size), { x: 248, y: 0 });
  assert.deepEqual(freeSpot([{ x: 100, y: 50, kind: "paper" }], { x: 0, y: 0 }, size), { x: 496, y: 0 });
  const row = [0, 248, 496].map((x) => ({ x, y: 0, kind: "note" as const }));
  assert.deepEqual(freeSpot(row, { x: 0, y: 0 }, size), { x: 0, y: 148 });
  assert.deepEqual(freeSpot([{ x: 0, y: 0, kind: "frame" }], { x: 0, y: 0 }, size), { x: 0, y: 0 });
});
