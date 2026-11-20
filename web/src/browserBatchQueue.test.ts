import assert from "node:assert/strict";
import { test } from "node:test";
import { BATCH_GAP_MS, BATCH_LIMIT, batchReducer, current, planBatch, waitBeforeNext, type BatchPaper } from "./browserBatchQueue.ts";

const paper = (id: string, over: Partial<BatchPaper> = {}): BatchPaper => ({ id, doi: `10.1000/${id}`, has_pdf: false, title: `Paper ${id}`, ...over });

test("只排入缺 PDF 且有 DOI 的论文，单批不超过上限", () => {
  const papers = [paper("a", { has_pdf: true }), paper("b", { doi: null }), ...Array.from({ length: 25 }, (_, i) => paper(`p${i}`))];
  const state = planBatch(papers);
  assert.equal(state.queue.length, BATCH_LIMIT);
  assert.equal(state.overflow, 5);
  assert.ok(state.queue.every((item) => item.doi && !item.has_pdf));
  assert.equal(state.phase, "idle");
});

test("相同 DOI 只排一次", () => {
  assert.equal(planBatch([paper("a"), paper("b", { doi: "10.1000/A" })]).queue.length, 1);
});

test("每篇结束后至少等待间隔再开始下一篇", () => {
  let state = batchReducer(planBatch([paper("a"), paper("b")]), { type: "start", at: 0 });
  assert.equal(current(state)?.id, "a");
  state = batchReducer(state, { type: "attached", at: 1_000 });
  assert.equal(state.phase, "cooldown");
  assert.equal(waitBeforeNext(state, 2_000), BATCH_GAP_MS - 1_000);
  assert.equal(waitBeforeNext(state, 1_000 + BATCH_GAP_MS + 10), 0);
  state = batchReducer(state, { type: "next", at: 6_000 });
  assert.equal(state.phase, "running");
  assert.equal(current(state)?.id, "b");
});

test("需要登录时暂停，处理后继续；其他失败跳过并在结束时列出", () => {
  let state = batchReducer(planBatch([paper("a"), paper("b"), paper("c")]), { type: "start", at: 0 });
  state = batchReducer(state, { type: "attention", reason: "sign-in", at: 10 });
  assert.equal(state.phase, "paused");
  state = batchReducer(state, { type: "resumed" });
  assert.equal(state.phase, "running");
  state = batchReducer(state, { type: "attached", at: 20 });
  state = batchReducer(state, { type: "next", at: 6_000 });
  state = batchReducer(state, { type: "attention", reason: "no-pdf", at: 6_100 });
  assert.equal(state.phase, "cooldown");
  state = batchReducer(state, { type: "next", at: 12_000 });
  state = batchReducer(state, { type: "failed", reason: "verify", at: 12_100 });
  assert.equal(state.phase, "finished");
  assert.deepEqual(state.succeeded, ["a"]);
  assert.deepEqual(state.failed.map(({ id, reason }) => [id, reason]), [["b", "no-pdf"], ["c", "verify"]]);
});

test("取消后不再处理后续事件", () => {
  let state = batchReducer(planBatch([paper("a"), paper("b")]), { type: "start", at: 0 });
  state = batchReducer(state, { type: "cancel" });
  assert.equal(state.phase, "cancelled");
  assert.equal(batchReducer(state, { type: "attached", at: 5 }), state);
  assert.equal(batchReducer(state, { type: "next", at: 9_000 }), state);
});
