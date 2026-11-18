import assert from "node:assert/strict";
import test from "node:test";
import { cellSummary, facetMarkClass, relationPhrase, verifiedHighlights } from "./topicExport.ts";

test("有向关系按当前论文视角区分主动和被动，对称关系固定表述", () => {
  assert.equal(relationPhrase("extends", "incoming"), "后来扩展了本文");
  assert.equal(relationPhrase("extends", "outgoing"), "本文扩展了它");
  assert.equal(relationPhrase("uses_method_of", "outgoing"), "使用了它的方法");
  assert.equal(relationPhrase("contradicts", "symmetric"), "结论相悖");
});

test("对比表单元格摘要兼容单条证据、列表证据与缺失提取", () => {
  assert.equal(cellSummary(null, "method"), "未提取");
  assert.equal(cellSummary({ method: { text: "Sparse Attention", page: 2 } }, "method"), "Sparse Attention");
  assert.equal(
    cellSummary({ datasets: [{ text: "ImageNet" }, { text: "CIFAR-10" }] }, "datasets"),
    "ImageNet；CIFAR-10",
  );
  assert.equal(cellSummary({ datasets: [] }, "datasets"), "—");
});

test("分面高亮只保留通过原文校验的条目并映射对应样式名", () => {
  assert.equal(facetMarkClass("innovation"), "hl hl-novelty");
  assert.equal(facetMarkClass("method"), "hl hl-method");
  const filtered = verifiedHighlights({
    highlights: [
      { kind: "goal", quote: "Verified goal sentence", page: 0, verified: true, bbox: [10, 20, 300, 40] },
      { kind: "innovation", quote: "Unverified quote", page: 1, verified: false },
      { kind: "result", quote: "", page: 2, verified: true },
    ],
  });
  assert.equal(filtered.length, 1);
  assert.equal(filtered[0]?.kind, "goal");
});
