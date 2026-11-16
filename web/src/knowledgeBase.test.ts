import assert from "node:assert/strict";
import { test } from "node:test";
import {
  groupLabel, hasMore, mergeSourceLabel, promptTitle, reviewBar, tally, translation, weekLabel,
  type MyConceptRow, type ReviewItem, type ReviewSummary,
} from "./knowledgeBase.ts";

const NOW = new Date(2026, 10, 18, 10, 0);

test("是否还有下一页看服务端的总数，不看这一页的长度", () => {
  assert.equal(hasMore({ total: 57, limit: 20, offset: 0 }, 20), true);
  assert.equal(hasMore({ total: 57, limit: 20, offset: 40 }, 17), false);
  assert.equal(hasMore({ total: 200, limit: 200, offset: 0 }, 200), false);
  assert.equal(hasMore({ total: 1036, limit: 200, offset: 0 }, 200), true);
});

test("周分组：本周、上周、更早写日期", () => {
  assert.equal(weekLabel("2026-11-16", NOW), "本周");
  assert.equal(weekLabel("2026-11-09", NOW), "上周");
  assert.equal(weekLabel("2026-10-26", NOW), "10 月 26 日那周");
  assert.equal(weekLabel("", NOW), "更早");
});

test("按论文分组用论文标题，没有已读论文的单列", () => {
  const row = (group: string, title: string) => ({ group, group_title: title }) as MyConceptRow;
  assert.equal(groupLabel(row("P1", "LIME"), "paper", NOW), "《LIME》");
  assert.equal(groupLabel(row("", ""), "paper", NOW), "没有对应的已读论文");
});

test("复习条：有到期显示数量，否则给下次时间或引导", () => {
  const base: ReviewSummary = { due: 0, next_due_at: null, tomorrow: 0, learning: 0, mastered: 0, pending: 0, session_limit: 20 };
  assert.deepEqual(reviewBar({ ...base, due: 6 }, NOW), { kind: "due", text: "6 个概念到了复习时间" });
  const later = reviewBar({ ...base, learning: 2, next_due_at: new Date(2026, 10, 19, 9).toISOString() }, NOW);
  assert.equal(later.kind, "later");
  assert.match(later.text, /明天/);
  assert.equal(reviewBar({ ...base, pending: 3 }, NOW).kind, "empty");
  assert.match(reviewBar({ ...base, pending: 3 }, NOW).text, /待整理/);
});

test("提示随出题形式变化，译名放在前面", () => {
  const item = {
    name: "LIME", aliases: [{ name: "局部可解释模型", language: "zh" }],
    prompt: { form: "explain", prompt: null },
  } as unknown as ReviewItem;
  assert.equal(translation(item), "局部可解释模型");
  assert.equal(promptTitle(item), "用自己的话说说：局部可解释模型（LIME）是什么？");
  assert.equal(promptTitle({ ...item, prompt: { ...item.prompt, form: "reanswer", prompt: "为什么有效？" } }), "为什么有效？");
  assert.equal(promptTitle({ ...item, prompt: { ...item.prompt, form: "recognize", prompt: "____ is" } }), "下面这段定义说的是哪个概念？");
});

test("译名取中文别名，与原名相同时不重复", () => {
  assert.equal(translation({ name: "Attention", aliases: [{ name: "Attention", language: "en" }, { name: "注意力", language: "zh" }] }), "注意力");
  assert.equal(translation({ name: "Attention", aliases: [] }), "");
});

test("小结统计各档数量", () => {
  assert.deepEqual(tally(["remembered", "forgot", "remembered", "skipped"]), { remembered: 2, fuzzy: 0, forgot: 1, skipped: 1 });
});

test("英文术语与中文之间留空格", () => {
  const item = { name: "ACS-ATCN", aliases: [], prompt: { form: "explain", prompt: null } } as unknown as ReviewItem;
  assert.equal(promptTitle(item), "用自己的话说说：ACS-ATCN 是什么？");
  const zh = { ...item, name: "注意力", aliases: [] } as ReviewItem;
  assert.equal(promptTitle(zh), "用自己的话说说：注意力是什么？");
});

test("按类型分组：类型名，空的是未分类", () => {
  const row = (group: string) => ({ group, group_title: "" }) as MyConceptRow;
  assert.equal(groupLabel(row("method"), "kind", NOW), "方法");
  assert.equal(groupLabel(row("dataset"), "kind", NOW), "数据集");
  assert.equal(groupLabel(row(""), "kind", NOW), "未分类");
});

test("合并候选标明来源", () => {
  assert.equal(mergeSourceLabel("rule"), "规则提示");
  assert.equal(mergeSourceLabel("model"), "模型提议");
});
