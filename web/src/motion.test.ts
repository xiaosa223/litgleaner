import assert from "node:assert/strict";
import { test } from "node:test";
import { rollValue, slideDirection } from "./motion.ts";

test("切到后面的标签向前滑，切到前面的向后滑", () => {
  const order = ["survey", "route", "map"];
  assert.equal(slideDirection(order, "survey", "map"), 1);
  assert.equal(slideDirection(order, "map", "route"), -1);
});

test("标签没变或不在列表里时不滑动", () => {
  const order = ["survey", "route"];
  assert.equal(slideDirection(order, "route", "route"), 0);
  assert.equal(slideDirection(order, "gone", "route"), 0);
  assert.equal(slideDirection(order, "route", "gone"), 0);
});

test("数字滚动：起点、终点精确，中途是整数且不越界", () => {
  assert.equal(rollValue(10, 110, 0), 10);
  assert.equal(rollValue(10, 110, 1), 110);
  const mid = rollValue(10, 110, 0.5);
  assert.ok(Number.isInteger(mid) && mid > 10 && mid < 110, `got ${mid}`);
});

test("数字滚动：先快后慢，进度越界时夹住，减小也适用", () => {
  assert.ok(rollValue(0, 100, 0.5) > 50);
  assert.equal(rollValue(0, 100, 2), 100);
  assert.equal(rollValue(0, 100, -1), 0);
  assert.equal(rollValue(100, 0, 1), 0);
  assert.ok(rollValue(100, 0, 0.5) < 50);
});

test("等待图标来回循环：先变大再变小，不在两端重复", async () => {
  const { WAIT_FRAMES, waitFrame } = await import("./motion.ts");
  const n = WAIT_FRAMES.length;
  const seq = Array.from({ length: 2 * n - 2 }, (_, i) => waitFrame(i));
  assert.deepEqual(seq.slice(0, n), [...WAIT_FRAMES]);
  assert.deepEqual(seq.slice(n), [...WAIT_FRAMES].reverse().slice(1, n - 1));
  assert.equal(waitFrame(2 * n - 2), WAIT_FRAMES[0]);
  assert.equal(waitFrame(-1), WAIT_FRAMES[0]);
});

test("等待不到 3 秒不显示用时，之后按秒、分显示", async () => {
  const { elapsedLabel } = await import("./motion.ts");
  assert.equal(elapsedLabel(0), null);
  assert.equal(elapsedLabel(2999), null);
  assert.equal(elapsedLabel(3000), "3 秒");
  assert.equal(elapsedLabel(59_999), "59 秒");
  assert.equal(elapsedLabel(60_000), "1 分 0 秒");
  assert.equal(elapsedLabel(125_400), "2 分 5 秒");
});
