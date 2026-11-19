import assert from "node:assert/strict";
import { test } from "node:test";
import { fulltextSegments, paperFilters, providerLabel, shownPapers, stageTrail, type PaperProgress } from "./surveyPapers.ts";

const paper = (id: string, stage: string, state: PaperProgress["state"], extra: Partial<PaperProgress> = {}): PaperProgress =>
  ({ paper_id: id, title: id, stage, state, note: null, fulltext_source: null, score: null, pdf_missing: false, ...extra });

test("正在处理和等待的论文排在最前，其余保持后端顺序", () => {
  const papers = [paper("a", "triage", "done"), paper("b", "acquire", "waiting"), paper("c", "parse", "running"), paper("d", "triage", "dropped")];
  assert.deepEqual(shownPapers(papers, "all").map((p) => p.paper_id), ["c", "b", "a", "d"]);
});

test("按阶段筛选只看停在该阶段的论文，未通过和失败单独成组", () => {
  const papers = [paper("a", "triage", "dropped"), paper("b", "acquire", "running"), paper("c", "acquire", "failed"), paper("d", "acquire", "queued")];
  assert.deepEqual(shownPapers(papers, "acquire").map((p) => p.paper_id), ["b", "d"]);
  assert.deepEqual(shownPapers(papers, "dropped").map((p) => p.paper_id), ["a"]);
  assert.deepEqual(shownPapers(papers, "failed").map((p) => p.paper_id), ["c"]);
});

test("筛选项只列有论文的分组并带篇数", () => {
  const papers = [paper("a", "triage", "dropped"), paper("b", "acquire", "running"), paper("c", "acquire", "queued")];
  assert.deepEqual(paperFilters(papers), [
    { key: "all", label: "全部", count: 3 }, { key: "acquire", label: "取全文", count: 2 }, { key: "dropped", label: "未通过初筛", count: 1 },
  ]);
});

test("阶段轨迹：走过的阶段完成，当前阶段带状态，后面的未开始", () => {
  assert.deepEqual(stageTrail(paper("a", "acquire", "waiting")).slice(0, 3), [
    { stage: "triage", label: "初筛", state: "done" }, { stage: "acquire", label: "取全文", state: "waiting" }, { stage: "parse", label: "解析", state: "todo" },
  ]);
});

test("全文来源条按篇数排序，没有全文放最后，名称可读", () => {
  const segments = fulltextSegments([{ provider: "missing", count: 4 }, { provider: "instsci", count: 5 }, { provider: "unpaywall", count: 12 }]);
  assert.deepEqual(segments.map((s) => [s.label, s.count]), [["开放获取（Unpaywall）", 12], ["InstSci", 5], ["无 PDF", 4]]);
  assert.equal(segments.reduce((sum, s) => sum + s.share, 0), 1);
});

test("未知来源显示原名", () => {
  assert.equal(providerLabel("my_lab_mirror"), "my_lab_mirror");
});
