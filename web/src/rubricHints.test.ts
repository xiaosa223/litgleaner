import assert from "node:assert/strict";
import { test } from "node:test";
import { gateHint, provisionalHint, tierHint, weightHint } from "./rubricHints.ts";
import { rebalanceWeight, totalWeight, type RubricUpdateBody } from "./rubricForm.ts";

const dim = (key: string, weight: number) => ({
  key, label: key, weight, requires_fulltext: false, question: "?", anchors: { "0": "无关", "3": "可借鉴", "5": "直接解决核心问题" },
});

function draft(weights: number[], venue = 0): RubricUpdateBody {
  return {
    levels_max: 5,
    dimensions: weights.map((w, i) => dim("d" + i, w)),
    gates: [], tiers: [], provisional: { tier: "need_fulltext", min_score: 60 }, exclusions: [],
    bibliometrics: {
      venue_impact: { enabled: venue > 0, weight: venue, preprint_policy: "exempt", min_impact_factor: null, allowed_tiers: [] },
      citation_impact: { enabled: false, weight: 0, grace_days: 180, use_topic_citations: true, min_citations_after_years: null },
    },
  };
}

test("调一个权重时其余按比例让出，合计始终 100", () => {
  const next = rebalanceWeight(draft([40, 30, 30]), { kind: "dim", index: 0 }, 70);
  assert.equal(next.dimensions[0].weight, 70);
  assert.equal(totalWeight(next), 100);
  assert.equal(next.dimensions[1].weight, 15);
  assert.equal(next.dimensions[2].weight, 15);
});

test("期刊影响力权重也参与让出，每项至少 1", () => {
  const next = rebalanceWeight(draft([50, 40], 10), { kind: "venue", index: 0 }, 99);
  assert.equal(totalWeight(next), 100);
  assert.ok(next.dimensions.every(d => d.weight >= 1));
  assert.equal(next.bibliometrics.venue_impact.weight, 98);
});

test("只有一项时权重固定为 100", () => {
  const next = rebalanceWeight(draft([100]), { kind: "dim", index: 0 }, 40);
  assert.equal(next.dimensions[0].weight, 100);
});

test("权重说明用最高档的锚点讲清调高调低的后果", () => {
  const text = weightHint(dim("r", 30), 5);
  assert.match(text, /调高/);
  assert.match(text, /直接解决核心问题/);
  assert.match(text, /调低/);
});

test("门槛、分数线、临时线都写明调整方向的后果", () => {
  assert.match(gateHint(2), /低于 2 分/);
  assert.match(gateHint(null), /只影响排序/);
  assert.match(tierHint("必读"), /调高.*更少/);
  assert.match(provisionalHint(), /调高.*调低/s);
});
