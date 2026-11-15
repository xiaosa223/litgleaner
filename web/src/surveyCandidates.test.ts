import assert from "node:assert/strict";
import { test } from "node:test";
import { candidateGroups, rejectedNote, unanchored, type SurveyCandidate } from "./surveyCandidates.ts";

const paper = (title: string, match: SurveyCandidate["match"], published_at: string | null = null): SurveyCandidate =>
  ({ key: title, record: { title, published_at }, match });

test("按命中方式分组：必须词在前，其次引用锚点论文，再是普通检索词，组内保持取回顺序", () => {
  const groups = candidateGroups([
    paper("C", { kind: "term", terms: ["UAV"] }),
    paper("B", { kind: "cites_anchor", terms: [] }, "2025-03-01"),
    paper("A", { kind: "anchor", terms: ["RflyMAD"] }, "2026-01-01"),
    paper("A2", { kind: "anchor", terms: ["RflyMAD"] }),
  ]);
  assert.deepEqual(groups.map((g) => g.label), ["标题或摘要里出现必须词 RflyMAD", "引用了锚点论文", "标题或摘要里出现 UAV"]);
  assert.deepEqual(groups[0].titles, ["A（2026）", "A2"]);
  assert.deepEqual(groups[1].titles, ["B（2025）"]);
});

test("同一种命中方式里，篇数多的检索词排在前面", () => {
  const groups = candidateGroups([
    paper("a", { kind: "term", terms: ["x"] }),
    paper("b", { kind: "term", terms: ["y"] }),
    paper("c", { kind: "term", terms: ["y"] }),
  ]);
  assert.deepEqual(groups.map((g) => [g.label, g.titles.length]), [["标题或摘要里出现 y", 2], ["标题或摘要里出现 x", 1]]);
});

test("旧预览没有命中方式时归为一组", () => {
  const groups = candidateGroups([paper("a", null), { key: "b", record: { title: "b" } }]);
  assert.deepEqual(groups, [{ key: "unknown", label: "候选论文", titles: ["a", "b"] }]);
});

test("全部候选都只是普通检索词命中时，说明这个课题没有必须词", () => {
  assert.equal(unanchored([paper("a", { kind: "term", terms: ["x"] })]), true);
  assert.equal(unanchored([paper("a", { kind: "term", terms: ["x"] }), paper("b", { kind: "anchor", terms: ["y"] })]), false);
  assert.equal(unanchored([paper("a", null)]), false);
  assert.equal(unanchored([]), false);
});

test("本地排除的篇数：有才说明", () => {
  assert.match(rejectedNote(12)!, /12 篇/);
  assert.equal(rejectedNote(0), null);
});
