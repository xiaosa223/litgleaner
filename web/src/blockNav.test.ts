import assert from "node:assert/strict";
import { test } from "node:test";
import { nextBlock } from "./blockNav.ts";
import type { Block } from "./types.ts";

const block = (index: number, translatable = true, bbox: Block["bbox"] = [0, 0, 1, 1]): Block =>
  ({ index, kind: "text", text: "", page: 0, bbox, caption: null, translatable });

test("向下跳到下一个可翻译且有位置的块", () => {
  const blocks = [block(0), block(1, false), block(2, true, null), block(3)];
  assert.equal(nextBlock(blocks, 0, 1)?.index, 3);
});

test("向上跳到上一个", () => {
  assert.equal(nextBlock([block(0), block(1), block(2)], 2, -1)?.index, 1);
});

test("到头时没有下一个", () => {
  assert.equal(nextBlock([block(0), block(1)], 1, 1), null);
  assert.equal(nextBlock([block(0), block(1)], 0, -1), null);
});
