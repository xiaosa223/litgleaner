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
