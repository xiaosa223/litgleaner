import assert from "node:assert/strict";
import { test } from "node:test";
import { addAnchorPaper, anchorAdvice, draftEditor, editorFrom, parseDoi, queryBody, queryError, reasonFor, splitList, unresolvedWorks, type QueryDraft } from "./topicQuery.ts";

const draft: QueryDraft = {
  topic_id: "t", plan_hash: "p", model: "m", created_at: "2026-11-13T00:00:00Z", reading_language: "zh-CN",
  include: [{ term: "EEG foundation model", reason: "对应研究内容", synonyms: ["brain foundation model"] }],
  exclude: [{ term: "fMRI", reason: "你说不关心影像" }],
  glossary: [{ forms: ["foundation model"], translation: "基础模型", definition: "大规模预训练模型", source: null }],
  seed_titles: [], warnings: [],
};

test("从当前检索式生成编辑表：同义词按检索词归位", () => {
  const editor = editorFrom({ include: ["a", "b"], synonyms: { a: ["a1", "a2"] }, exclude: ["x"] }, []);
  assert.deepEqual(editor.include, [{ term: "a", synonyms: "a1, a2", anchor: false }, { term: "b", synonyms: "", anchor: false }]);
  assert.deepEqual(editor.anchorPapers, []);
  assert.deepEqual(editor.exclude, ["x"]);
});

test("从草稿生成编辑表，并能查到每个词的理由（不分大小写）", () => {
  const editor = draftEditor(draft);
  assert.equal(editor.include[0].term, "EEG foundation model");
  assert.equal(editor.glossary[0].translation, "基础模型");
  assert.equal(reasonFor(draft, "include", "eeg FOUNDATION model"), "对应研究内容");
  assert.equal(reasonFor(draft, "exclude", "fmri"), "你说不关心影像");
  assert.equal(reasonFor(null, "include", "x"), null);
});

test("同义词可以用中英文逗号、分号或换行分隔", () => {
  assert.deepEqual(splitList("a, b，c；d\ne;; "), ["a", "b", "c", "d", "e"]);
});

test("请求体：去掉空行；没有检索词或排除词与检索词重叠时给出说明", () => {
  const editor = { include: [{ term: " a ", synonyms: "b", anchor: true }, { term: "", synonyms: "", anchor: false }], anchorPapers: [{ doi: "10.1/x", title: null }], exclude: ["", "c"], glossary: [{ term: "", translation: "", definition: "" }] };
  const ok = queryBody(editor);
  assert.deepEqual(ok, { body: { include: [{ term: "a", synonyms: ["b"], anchor: true }], anchor_dois: ["10.1/x"], exclude: ["c"], glossary: [] }, error: null });
  assert.match(queryBody({ ...editor, include: [] }).error!, /至少/);
  assert.match(queryBody({ ...editor, exclude: ["B"] }).error!, /排除词/);
});

test("术语的多个原文写法原样保存，不合并成一个字符串", () => {
  const editor = editorFrom({ include: ["a"], synonyms: {}, exclude: [] }, [{ forms: ["LLM", "large language model"], translation: "大语言模型", definition: null, source: null }]);
  assert.deepEqual(queryBody(editor).body!.glossary, [{ forms: ["LLM", "large language model"], translation: "大语言模型", definition: null }]);
});

test("只填了一半的术语不静默丢掉，提示补全", () => {
  const editor = { include: [{ term: "a", synonyms: "", anchor: false }], anchorPapers: [], exclude: [], glossary: [{ term: "LLM", translation: " ", definition: "" }] };
  assert.match(queryBody(editor).error!, /LLM.*译名/);
  assert.match(queryBody({ ...editor, glossary: [{ term: "", translation: "大模型", definition: "" }] }).error!, /原文/);
});

test("错误码换成中文说明，不认识的原样显示", () => {
  assert.match(queryError("topic_changed_on_disk"), /刷新/);
  assert.equal(queryError("网络断了"), "网络断了");
});

const anchored: QueryDraft = {
  ...draft,
  include: [
    { term: "RflyMAD", reason: "数据集名", synonyms: ["RflyMAD dataset"], anchor: true },
    { term: "feature extraction", reason: "关注点", synonyms: [], anchor: false },
  ],
  anchor_works: [
    { title: "RflyMAD: A dataset for multicopter fault detection and health assessment", reason: "数据集论文", doi: "10.1177/02783649241305153" },
    { title: "查不到的论文", reason: "", doi: null },
  ],
};

test("草稿里的锚点词和查到 DOI 的锚点论文进入编辑表，查不到的单独列出", () => {
  const editor = draftEditor(anchored);
  assert.deepEqual(editor.include.map((row) => row.anchor), [true, false]);
  assert.deepEqual(editor.anchorPapers, [{ doi: "10.1177/02783649241305153", title: "RflyMAD: A dataset for multicopter fault detection and health assessment" }]);
  assert.deepEqual(unresolvedWorks(anchored).map((work) => work.title), ["查不到的论文"]);
  assert.deepEqual(unresolvedWorks(draft), []);
});

test("当前检索式里的锚点词按不分大小写的写法归位，锚点论文带标题", () => {
  const editor = editorFrom({
    include: ["RflyMAD", "UAV"], synonyms: {}, exclude: [], anchors: ["rflymad"],
    anchor_papers: [{ doi: "10.1/x", title: "T" }],
  }, []);
  assert.deepEqual(editor.include.map((row) => row.anchor), [true, false]);
  assert.deepEqual(editor.anchorPapers, [{ doi: "10.1/x", title: "T" }]);
});

test("DOI 可以带 doi.org 前缀，统一成小写；不是 DOI 的拒绝", () => {
  assert.equal(parseDoi(" https://doi.org/10.1177/02783649241305153 "), "10.1177/02783649241305153");
  assert.equal(parseDoi("doi: 10.1109/TR.2026.3733401"), "10.1109/tr.2026.3733401");
  assert.equal(parseDoi("RflyMAD"), null);
  assert.equal(parseDoi("arXiv:2311.11340"), null);
});

test("添加锚点论文：非法、重复、超过上限都给出说明，不改编辑表", () => {
  const empty = draftEditor(draft);
  const added = addAnchorPaper(empty, "10.1000/X");
  assert.deepEqual(added.editor.anchorPapers, [{ doi: "10.1000/x", title: null }]);
  assert.equal(added.error, null);
  assert.match(addAnchorPaper(empty, "not a doi").error!, /DOI/);
  assert.equal(addAnchorPaper(empty, "not a doi").editor, empty);
  assert.match(addAnchorPaper(added.editor, "https://doi.org/10.1000/x").error!, /已经/);
  const full = { ...empty, anchorPapers: Array.from({ length: 10 }, (_, i) => ({ doi: `10.1000/${i}`, title: null })) };
  assert.match(addAnchorPaper(full, "10.1000/new").error!, /最多/);
});

test("多个检索词都没标必须出现、也没有锚点论文时提醒；标了或只有一个词时不提醒", () => {
  assert.match(anchorAdvice(draftEditor({ ...anchored, include: anchored.include.map((t) => ({ ...t, anchor: false })), anchor_works: [] }))!, /必须出现/);
  assert.equal(anchorAdvice(draftEditor(anchored)), null);
  assert.equal(anchorAdvice(draftEditor(draft)), null);
});

test("服务端说锚点论文的 DOI 不对时给出能照着做的话", () => {
  assert.match(queryError("anchor_doi_invalid"), /DOI/);
});
