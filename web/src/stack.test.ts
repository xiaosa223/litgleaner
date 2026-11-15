import assert from "node:assert/strict";
import { test } from "node:test";
import { stackBlocks } from "./stack.ts";

const bottoms = (tops: number[], heights: number[]) => tops.map((t, i) => t + heights[i]);

test("不重叠时和原文段落同高", () => {
  const { tops, fits } = stackBlocks([0, 100, 300], [50, 50, 50], 0, 1000, 10);
  assert.deepEqual(tops, [0, 100, 300]);
  assert.ok(fits);
});

test("重叠时依次下移，留出间距", () => {
  const { tops } = stackBlocks([0, 20], [50, 50], 0, 1000, 10);
  assert.deepEqual(tops, [0, 60]);
});

test("不压住顶部按钮", () => {
  assert.deepEqual(stackBlocks([0], [50], 30, 1000, 10).tops, [30]);
});

test("下移后超出页底时整体上提，不伸进下一页的译文栏", () => {
  // 选中翻译新增一段后，后面几段被推到页底以外：复现截图里两页译文叠在一起
  const heights = [200, 300, 300];
  const { tops, fits } = stackBlocks([100, 400, 700], heights, 0, 1000, 10);
  assert.ok(fits);
  const ends = bottoms(tops, heights);
  assert.ok(ends[2] <= 1000, `last bottom ${ends[2]}`);
  for (let i = 1; i < tops.length; i++) assert.ok(tops[i] >= ends[i - 1] + 10, "相邻两段不重叠");
  assert.ok(tops[0] >= 0);
});

test("上提时不越过顶部按钮，也不动放得下的前几段", () => {
  const heights = [100, 100, 400];
  const { tops } = stackBlocks([40, 300, 700], heights, 30, 1000, 10);
  assert.equal(tops[0], 40);
  assert.equal(tops[2] + heights[2], 1000);
  assert.ok(tops[1] + heights[1] <= tops[2] - 10);
});

test("总高度超过一页时报告放不下", () => {
  const { tops, fits } = stackBlocks([0, 500], [600, 600], 0, 1000, 10);
  assert.equal(fits, false);
  assert.deepEqual(tops, [0, 610]); // 放不下时按顺序排开，由调用方缩字号或让栏内滚动
});
