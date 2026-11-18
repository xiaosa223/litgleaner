import assert from "node:assert/strict";
import test from "node:test";
import { cellSummary, relationPhrase } from "./topicExport.ts";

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
