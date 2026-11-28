import assert from "node:assert/strict";
import { test } from "node:test";
import { columnRights, columnsOf, layoutTranslated, overlayLineHeight, type LayoutItem } from "./transLayout.ts";

const item = (index: number, bbox: [number, number, number, number], need?: number): LayoutItem =>
  ({ index, bbox, need: need ?? bbox[3] - bbox[1] });

test("双栏版式按水平重叠分成两栏", () => {
  const items = [item(0, [60, 100, 480, 200]), item(1, [520, 100, 940, 200]), item(2, [60, 220, 480, 300])];
  const columns = columnsOf(items).map((column) => column.map((x) => x.index));
  assert.deepEqual(columns, [[0, 2], [1]]);
});

test("放得下时保持原位", () => {
  const placed = layoutTranslated([item(0, [60, 100, 480, 200])], []);
  assert.deepEqual(placed.get(0), { top: 100, height: 100, clamped: false });
});

test("放不下时占用下方空白", () => {
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 150), item(1, [60, 400, 480, 450])], []);
  assert.deepEqual(placed.get(0), { top: 100, height: 150, clamped: false });
  assert.deepEqual(placed.get(1), { top: 400, height: 50, clamped: false });
});

test("延展时依次下推同一栏后面的块", () => {
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 180), item(1, [60, 210, 480, 300])], [], 1000, 4);
  assert.deepEqual(placed.get(1), { top: 284, height: 90, clamped: false });
});

test("不影响另一栏", () => {
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 400), item(1, [520, 150, 940, 250])], []);
  assert.deepEqual(placed.get(1), { top: 150, height: 100, clamped: false });
});

test("不越过下方的图表，越不过时截断", () => {
  const figure: [number, number, number, number] = [60, 260, 480, 500];
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 300)], [figure], 1000, 4);
  assert.deepEqual(placed.get(0), { top: 100, height: 156, clamped: true });
});

test("被推进图表的块跳到图表下方", () => {
  const figure: [number, number, number, number] = [60, 210, 480, 400];
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 108), item(1, [60, 202, 480, 205], 3)], [figure], 1000, 4);
  assert.deepEqual(placed.get(1), { top: 404, height: 3, clamped: false });
});

test("其他栏的图表不挡这一栏", () => {
  const figure: [number, number, number, number] = [520, 210, 940, 400];
  const placed = layoutTranslated([item(0, [60, 100, 480, 200], 300)], [figure]);
  assert.deepEqual(placed.get(0), { top: 100, height: 300, clamped: false });
});

test("到页底时截断", () => {
  const placed = layoutTranslated([item(0, [60, 900, 480, 960], 200)], [], 1000);
  assert.deepEqual(placed.get(0), { top: 900, height: 100, clamped: true });
});

test("被推到没有空间时退回原位并截断，不消失", () => {
  const placed = layoutTranslated([item(0, [60, 800, 480, 990], 400), item(1, [60, 992, 480, 998])], [], 1000, 4);
  const second = placed.get(1)!;
  assert.equal(second.top, 992);
  assert.equal(second.height, 6);
});

test("与本块原位置重叠的图表不算障碍，不把本块推走", () => {
  const sidebar: [number, number, number, number] = [60, 90, 300, 400];
  const placed = layoutTranslated([item(0, [60, 100, 300, 200], 150)], [sidebar]);
  assert.deepEqual(placed.get(0), { top: 100, height: 150, clamped: false });
});

test("通栏的作者行不会把左侧栏和摘要并成一栏（真实论文首页）", () => {
  const items = [item(1, [58, 254, 529, 271]), item(2, [58, 273, 623, 286]), item(7, [58, 365, 287, 388]),
    item(8, [58, 395, 211, 462]), item(10, [332, 364, 937, 486], 200), item(12, [57, 539, 485, 712]), item(15, [507, 691, 939, 796])];
  const columns = columnsOf(items).map((column) => column.map((x) => x.index));
  assert.deepEqual(columns, [[1, 2, 7, 8, 12], [10, 15]]);
  assert.equal(layoutTranslated(items, []).get(7)?.top, 365);
});

test("右边接近栏右缘的块对齐到栏右缘，盖住两端对齐时估算偏窄的原文", () => {
  const items = [item(0, [80, 100, 491, 200]), item(1, [80, 220, 467, 260]), item(2, [526, 100, 910, 200]), item(3, [510, 220, 924, 300])];
  const rights = columnRights(items);
  assert.equal(rights.get(1), 491);
  assert.equal(rights.get(2), 924);
});

test("明显比栏窄的块（居中的公式、短标题）保持原宽", () => {
  const items = [item(0, [80, 100, 491, 200]), item(1, [256, 220, 379, 260])];
  assert.equal(columnRights(items).get(1), 379);
});

test("同栏里横跨两栏的宽块（版权说明）不把栏右缘撑宽", () => {
  const items = [item(0, [80, 240, 498, 541]), item(1, [80, 549, 467, 586]), item(2, [154, 928, 827, 949]),
    item(3, [294, 950, 702, 960])];
  assert.equal(columnRights(items).get(1), 498);
});

test("overlayLineHeight 按原块高度微调行高并限制在合理区间", () => {
  assert.equal(overlayLineHeight(100, 14, 1), 1.35);
  assert.equal(overlayLineHeight(84, 14, 4), 1.48);
  assert.equal(overlayLineHeight(40, 14, 4), 1.2);
  assert.equal(overlayLineHeight(74, 14, 4), 1.32);
});
