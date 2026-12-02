import assert from "node:assert/strict";
import { test } from "node:test";
import { edgeLabel, tagLabel } from "../canvas/graph.ts";
import { phaseText } from "../chat/live.ts";
import { dueLabel, dueWhen, relationLabel } from "../guidance.ts";
import { groupLabel, kindLabel, promptTitle, reviewBar, weekLabel, type MyConceptRow, type ReviewItem } from "../knowledgeBase.ts";
import { qaStatus, type QaView } from "../qa.ts";
import { surveySteps } from "../surveySteps.ts";
import { en } from "./en.ts";
import { formatMessage, isValidBcp47, localizeError } from "./helpers.ts";
import { zhCN } from "./zh-CN.ts";

const CJK_RE = /[\u4e00-\u9fff]/;

function flatten(obj: Record<string, unknown>, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out.set(path, value);
    } else if (value && typeof value === "object") {
      for (const [subKey, subVal] of flatten(value as Record<string, unknown>, path)) {
        out.set(subKey, subVal);
      }
    } else {
      assert.fail(`Unexpected non-string leaf at ${path}`);
    }
  }
  return out;
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{([a-zA-Z0-9_]+)\}/g)].map((m) => m[1]).sort();
}

function assertEnglishText(value: string, label: string): void {
  assert.ok(value.trim().length > 0, `${label} should be non-empty`);
  assert.equal(CJK_RE.test(value), false, `${label} leaked CJK under "en": ${value}`);
}

test("zh-CN 与 en 消息表的全部键与占位符完全一致", () => {
  const zh = flatten(zhCN as unknown as Record<string, unknown>);
  const english = flatten(en as unknown as Record<string, unknown>);
  assert.deepEqual([...zh.keys()].sort(), [...english.keys()].sort());
  for (const [key, zhText] of zh) {
    const enText = english.get(key)!;
    assert.ok(zhText.trim().length > 0, `${key} zh-CN empty`);
    assert.ok(enText.trim().length > 0, `${key} en empty`);
    assert.deepEqual(placeholders(zhText), placeholders(enText), `placeholders differ at ${key}`);
  }
});

test("BCP 47 语言标签校验接受全球阅读语言并拒绝非法格式", () => {
  for (const valid of ["zh-CN", "en", "ja", "ko", "fr", "de", "es", "pt-BR", "sr-Cyrl-RS"]) {
    assert.equal(isValidBcp47(valid), true, valid);
  }
  for (const invalid of ["", "  ", "zh_CN", "x", "123", "en us", "ja/jp"]) {
    assert.equal(isValidBcp47(invalid), false, invalid);
  }
});

test("错误码按当前界面语言映射到说明文案", () => {
  assert.match(localizeError("subscription_background_task_unsupported", "zh-CN"), /ChatGPT/);
  assert.match(localizeError("subscription_background_task_unsupported", "en"), /user-initiated/i);
  assert.equal(formatMessage("Count {n}", { n: 5 }), "Count 5");
});

test("英文模式纯辅助函数返回非空英文且不夹带汉字", () => {
  const steps = surveySteps(
    {
      iteration: 1,
      rounds: 1,
      candidates: 12,
      collected: true,
      stages: Array.from({ length: 6 }, (_, i) => ({ name: `s${i}`, done: i === 0 ? 5 : 0, pending: i === 1 ? 3 : 0, dead: 0 })),
    },
    "en",
  );
  assert.equal(steps.length, 8);
  for (const step of steps) {
    assertEnglishText(step.label, `surveySteps.${step.key}.label`);
    assertEnglishText(step.hint, `surveySteps.${step.key}.hint`);
  }

  for (const phase of ["retrieving", "sending", "generating", "verifying", null] as const) {
    assertEnglishText(phaseText(phase, "GPT-5", "en"), `phaseText(${String(phase)})`);
  }

  for (const state of ["queued", "retrying", "configuration_required", "budget_exceeded", "failed", "done"] as const) {
    assertEnglishText(qaStatus({ state } as QaView, "en"), `qaStatus(${state})`);
  }

  for (const rel of [
    { link_id: "1", kind: "prerequisite", direction: "out", concept_id: "c1", name: "MLP", reason: "", confirmed: true },
    { link_id: "2", kind: "prerequisite", direction: "in", concept_id: "c2", name: "CNN", reason: "", confirmed: true },
    { link_id: "3", kind: "similar", direction: "out", concept_id: "c3", name: "GNN", reason: "", confirmed: true },
    { link_id: "4", kind: "contrast", direction: "out", concept_id: "c4", name: "RNN", reason: "", confirmed: true },
  ] as const) {
    assertEnglishText(relationLabel({ ...rel }, "en"), `relationLabel(${rel.kind}.${rel.direction})`);
  }

  const now = new Date(2026, 10, 18, 10, 0);
  const tomorrow = new Date(2026, 10, 19, 9, 0).toISOString();
  assertEnglishText(dueLabel(tomorrow, now, "en"), "dueLabel(tomorrow)");
  assertEnglishText(dueWhen(tomorrow, now, "en"), "dueWhen(tomorrow)");

  assertEnglishText(
    reviewBar({ due: 3, next_due_at: null, tomorrow: 1, learning: 5, mastered: 2, pending: 0, session_limit: 20 }, now, "en").text,
    "reviewBar(due)",
  );
  assertEnglishText(
    reviewBar({ due: 0, next_due_at: tomorrow, tomorrow: 1, learning: 2, mastered: 0, pending: 0, session_limit: 20 }, now, "en").text,
    "reviewBar(later)",
  );
  assertEnglishText(
    reviewBar({ due: 0, next_due_at: null, tomorrow: 0, learning: 0, mastered: 0, pending: 2, session_limit: 20 }, now, "en").text,
    "reviewBar(empty)",
  );

  const reviewItem = {
    concept_id: "c1",
    name: "Attention",
    aliases: [],
    status: "learning",
    level: 1,
    reviews: 0,
    due_at: null,
    paper_titles: {},
    review_key: "k1",
    recall: null,
    prompt: { form: "explain", prompt: null, reference: "source", answers: [], definition: null, model_text: null, source: null },
  } as unknown as ReviewItem;
  assertEnglishText(promptTitle(reviewItem, "en"), "promptTitle(explain)");
  assertEnglishText(promptTitle({ ...reviewItem, prompt: { ...reviewItem.prompt, form: "recognize" } }, "en"), "promptTitle(recognize)");

  assertEnglishText(weekLabel("2026-10-26", now, "en"), "weekLabel(older)");
  assertEnglishText(groupLabel({ group: "P1", group_title: "Paper A" } as MyConceptRow, "paper", now, "en"), "groupLabel(paper)");
  assertEnglishText(kindLabel("method", "en"), "kindLabel(method)");
  assertEnglishText(edgeLabel("support", "en"), "edgeLabel(support)");
  assertEnglishText(tagLabel("conclusion", "en"), "tagLabel(conclusion)");
});
