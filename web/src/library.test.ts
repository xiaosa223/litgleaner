import assert from "node:assert/strict";
import { test } from "node:test";
import { statusOf } from "./library.ts";
import type { InboxItem } from "./types.ts";

const item = (id: string, over: Partial<InboxItem> = {}): InboxItem => ({
  paper_id: id, title: `Paper ${id}`, authors: ["Ada Lovelace"], venue: null, published_at: null, doi: null,
  score: null, tier_label: null, provisional: false, summary: null, topic_id: null, topic_name: null,
  pushed_at: null, reading_status: null, has_pdf: false, ...over,
});

test("没有阅读状态的论文算新推荐", () => {
  assert.equal(statusOf(item("x")), "new");
  assert.equal(statusOf(item("x", { reading_status: "read" })), "read");
});
