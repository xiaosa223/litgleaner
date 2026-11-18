import assert from "node:assert/strict";
import { test } from "node:test";
import {
  normalizeWeights,
  rubricChangeKind,
  semanticWillChange,
  slugifyKey,
  totalWeight,
  toUpdateBody,
  validateRubricDraft,
  type RubricDefinition,
} from "./rubricForm.ts";

const baseRubric: RubricDefinition = {
  schema_version: 1,
  id: "default",
  metric: { key: "reading_value", label: "阅读价值分", range: [0, 100] },
  levels: { min: 0, max: 5 },
  dimensions: [
    {
      key: "relevance",
      label: "相关性",
      weight: 60,
      requires_fulltext: false,
      question: "和课题目标有多接近？",
      anchors: { "0": "无关", "5": "核心解决" },
    },
    {
      key: "evidence",
      label: "证据可信度",
      weight: 40,
      requires_fulltext: true,
      question: "实验是否支撑结论？",
      anchors: { "0": "无实证", "5": "严谨可复现" },
    },
  ],
  gates: [{ dimension: "relevance", min_level: 2 }],
  tiers: [
    { key: "must_read", label: "必读", min_score: 80 },
    { key: "digest", label: "周报", min_score: 60 },
    { key: "drop", label: "不推送", min_score: 0 },
  ],
  provisional: { tier: "need_fulltext", min_score: 60 },
};

test("已保存的准则没有待保存提示，权重和评估规则分开提示", () => {
  const draft = toUpdateBody(baseRubric);
  assert.equal(rubricChangeKind(baseRubric, draft), null);
  draft.dimensions[0].weight -= 1;
  draft.dimensions[1].weight += 1;
  assert.equal(rubricChangeKind(baseRubric, draft), "policy");
  draft.dimensions[0].question += "请引用证据。";
  assert.equal(rubricChangeKind(baseRubric, draft), "semantic");
});

test("只调整权重或文献计量规则不会触发付费重评（semanticWillChange 为 false）", () => {
  const draft = toUpdateBody(baseRubric);
  assert.equal(semanticWillChange(baseRubric, draft), false);
  draft.dimensions[0].weight = 45;
  draft.dimensions[1].weight = 35;
  draft.bibliometrics.venue_impact.enabled = true;
  draft.bibliometrics.venue_impact.weight = 10;
  draft.bibliometrics.citation_impact.enabled = true;
  draft.bibliometrics.citation_impact.weight = 10;
  assert.equal(totalWeight(draft), 100);
  assert.equal(validateRubricDraft(draft), null);
  assert.equal(semanticWillChange(baseRubric, draft), false);
});

test("增删维度、改问题或新增硬性排除项会标记 semanticWillChange 为 true", () => {
  const draft = toUpdateBody(baseRubric);
  draft.exclusions.push({
    key: "private_data",
    label: "仅用私有数据",
    condition: "论文仅在未公开私有数据集上评测且无法复现",
    requires_fulltext: true,
  });
  assert.equal(semanticWillChange(baseRubric, draft), true);
});

test("一键凑齐 100% 同时按比例缩放主观维度与已启用的客观声誉维度", () => {
  const draft = toUpdateBody(baseRubric);
  draft.bibliometrics.venue_impact.enabled = true;
  draft.bibliometrics.venue_impact.weight = 20;
  assert.equal(totalWeight(draft), 120);
  assert.match(validateRubricDraft(draft)!, /100/);
  const fixed = normalizeWeights(draft);
  assert.equal(totalWeight(fixed), 100);
  assert.equal(validateRubricDraft(fixed), null);
});

test("需要全文的维度不能设为门槛，避免摘要阶段全军覆没", () => {
  const draft = toUpdateBody(baseRubric);
  draft.gates = [{ dimension: "evidence", min_level: 3 }];
  assert.match(validateRubricDraft(draft)!, /需要全文/);
});

test("自动生成不冲突的自定义键名", () => {
  assert.equal(slugifyKey("custom", ["custom_1", "custom_2"]), "custom_3");
});
