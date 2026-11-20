import assert from "node:assert/strict";
import { test } from "node:test";
import { assistantSuggestions } from "./assistantContext.ts";

test("课题页的起始问题带上课题名", () => {
  const items = assistantSuggestions({ kind: "topic", name: "脑电基础模型" });
  assert.ok(items && items.length >= 2);
  assert.ok(items.every(text => text.includes("脑电基础模型")));
});

test("知识库页给出关于概念的起始问题", () => {
  const items = assistantSuggestions({ kind: "knowledge" });
  assert.ok(items && items.some(text => text.includes("概念")));
});

test("其他页面用默认的全库问题", () => {
  assert.equal(assistantSuggestions({ kind: "library" }), undefined);
  assert.equal(assistantSuggestions(null), undefined);
});
