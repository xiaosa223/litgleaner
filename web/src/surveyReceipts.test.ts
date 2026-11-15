import assert from "node:assert/strict";
import { test } from "node:test";
import { allFailed, errorReason, receiptGroups, receiptNote, sourceName, uncoveredLines } from "./surveyReceipts.ts";
import type { SurveySource } from "./topicView.ts";

const src = (source: string, mode: string, fetched: number, over: Partial<SurveySource> = {}): SurveySource =>
  ({ source, mode, fetched, truncated: false, error: null, ...over });

test("来源用显示名，不认识的原样显示", () => {
  assert.equal(sourceName("semantic_scholar"), "Semantic Scholar");
  assert.equal(sourceName("europe_pmc"), "Europe PMC");
  assert.equal(sourceName("arxiv"), "arXiv");
  assert.equal(sourceName("my_source"), "my_source");
});

test("错误类名换成可读原因，不出现类名", () => {
  assert.equal(errorReason("RateLimited"), "来源限频");
  assert.equal(errorReason("SchemaChanged"), "来源返回格式异常");
  assert.equal(errorReason("TransientError: timeout"), "网络暂时失败");
  assert.equal(errorReason("AuthFailed"), "密钥无效");
  assert.equal(errorReason("WeirdError"), "查询失败");
});

test("同一来源同一方式的多次查询合并：篇数相加，截断和失败计数", () => {
  const groups = receiptGroups([
    src("openalex", "references", 25, { truncated: true }),
    src("semantic_scholar", "references", 0, { error: "SchemaChanged" }),
    src("openalex", "references", 37, { truncated: true }),
    src("semantic_scholar", "references", 0, { error: "SchemaChanged" }),
    src("semantic_scholar", "references", 46, { truncated: true }),
    src("openalex", "reviews", 30, { truncated: true }),
  ]);
  assert.deepEqual(groups.map((g) => [g.label, g.fetched]), [["OpenAlex", 92], ["Semantic Scholar", 46]]);
  const [reviews, refs] = groups[0].rows;
  assert.equal(reviews.modeLabel, "综述检索"); // 按检索方式的固定顺序排
  assert.deepEqual([refs.queries, refs.fetched, refs.truncated], [2, 62, 2]);
  const s2 = groups[1].rows[0];
  assert.deepEqual(s2.failures, [{ reason: "来源返回格式异常", count: 2 }]);
  assert.equal(receiptNote(s2), "查询 3 次，1 次结果超过上限，只取了前面一部分，2 次失败：来源返回格式异常");
  assert.equal(allFailed(s2), false);
});

test("只查一次的说明不带次数；全部失败可识别", () => {
  const [group] = receiptGroups([src("semantic_scholar", "reviews", 0, { error: "RateLimited" })]);
  assert.equal(receiptNote(group.rows[0]), "失败：来源限频");
  assert.equal(allFailed(group.rows[0]), true);
  assert.equal(receiptNote(receiptGroups([src("openalex", "recent", 3)])[0].rows[0]), "");
});

test("未覆盖范围：去重、合并截断、去掉配置键和类名", () => {
  const lines = uncoveredLines([
    "openalex/reviews 达到来源或调研上限，未覆盖剩余结果",
    "semantic_scholar/references 查询失败：SchemaChanged",
    "openalex/highly_cited 达到来源或调研上限，未覆盖剩余结果",
    "semantic_scholar/references 查询失败：SchemaChanged",
    "最终候选达到 candidate_limit=100，其余未纳入本轮",
    "highly_cited 没有启用支持该能力的来源",
    "种子 DOI 达到 seed_limit=5，其余未覆盖",
    "其他说明 expansion_limit=20",
  ]);
  assert.deepEqual(lines, [
    "Semantic Scholar 的参考文献扩展没有完成：来源返回格式异常",
    "候选论文超过每轮上限 100 篇，排在后面的这一轮没有处理",
    "高被引检索：现在启用的来源都不支持这项检索",
    "种子论文超过上限 5 篇，其余的没有用来顺着引用扩展",
    "其他说明 上限 20",
    "OpenAlex 的综述检索、高被引检索结果较多，只取了排在前面的部分",
  ]);
  for (const line of lines) assert.doesNotMatch(line, /SchemaChanged|_limit|semantic_scholar|openalex/);
});
