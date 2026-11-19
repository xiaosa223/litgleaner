const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../src/litgleaner/server/static");
const origin = "https://workspace.test";
const topic = { id: "t", name: "阅读工作区走查", goals: [{ id: "g1", text: "比较方法" }], terms: 2, status: "active" };
const rows = Array.from({ length: 40 }, (_, i) => ({
  paper_id: "p" + i, title: "Methods and datasets for reproducible research on long document comparisons: study " + i,
  reading_value: 80, extraction: { method: { text: "样本分组与对照方法。".repeat(40) }, datasets: "数据集 A", results: "实验结果。" },
  extraction_stale: false, score_stale: false, goal_links: [], goals: {},
}));
const mocks = {
  "/api/topics": [topic], "/api/inbox": { reading: [], queued: [], recommended: [], recommendation_counts: { t: 3 }, recommendation_total: 0, topics: [topic] },
  "/api/topics/t/survey/rounds": [{
    number: 1, candidates: 120, new_papers: 60, new_passed: 10, coverage: 10 / 120, cost_usd: 0,
    next_recommended: false, sources: [{ source: "openalex", mode: "recent", fetched: 198, truncated: true, error: null }],
    uncovered: ["openalex/recent 达到来源或调研上限，未覆盖剩余结果"],
  }],
  "/api/topics/t/survey/goals": { g1: 0 },
  "/api/topics/t/comparison-table": { rows, total: rows.length },
  "/api/session": { csrf_token: "test-only" },
  "/api/knowledge/summary": { due: 1, tomorrow: 0 },
  "/api/knowledge/review": { items: [], due: 0, limit: 10 },
  "/api/surveys/active": [],
};
const shortlist = [91, 83, 72].map((score, index) => ({
  ...rows[index + 14], score, authors: [], has_pdf: false, topic_id: "t", topic_name: topic.name,
  reading_status: index === 2 ? "reading" : null,
}));
const publication = {
  name: "Test Journal", issn: "2041-1723", publisher: "Test Publisher", indexes: ["SCIE"],
  tier: null, impact_factor: null, metrics: [
    { system: "JCR", year: 2025, subject: "Robotics", tier: "Q1", impact_factor: 4.2, source: "Fixture Library" },
  ],
};
const paper = {
  ...rows[15], authors: [], identifiers: {}, annotations: [], assessments: {}, has_pdf: false,
  has_document: false, reading: null, venue: "Test Journal", published_at: "2025-10-01", publication,
};
const note = { paper_title: paper.title, annotation: {
  id: "n", paper_id: "p15", kind: "note", body: "要复核方法对照的采样策略", page: null, quote: null,
} };
const libraryItem = { ...shortlist[1], venue: paper.venue, published_at: paper.published_at, publication };
mocks["/api/library"] = { items: [libraryItem], total: 1, topics: [topic], counts: { all: 1, reading: 1, queued: 0, new: 0, read: 1, abandoned: 0 } };
mocks["/api/notes"] = [note];
mocks["/api/search"] = { hits: [{ ...paper, id: "p15", kind: "paper", authorship: "author", page: null }] };
mocks["/api/recommendations"] = { items: shortlist, total: shortlist.length };
mocks["/api/papers/p15"] = paper;
mocks["/api/papers/p15/open"] = { status: "reading", position: null };
const thread = { id: "previous", scope: "library", title: "正在进行的全库会话" };
mocks["/api/qa/threads"] = [thread];
let messages = [];
let receivedPdf;
let receivedAsk;
let releaseAsk;
const holdAsk = new Promise(resolve => { releaseAsk = resolve; });

async function intercept(route) {
  const url = new URL(route.request().url());
  if (url.origin !== origin) return route.abort();
  if (url.pathname === "/api/inbox/files") {
    receivedPdf = { id: url.searchParams.get("paper_id"), body: route.request().postDataBuffer() };
    return route.fulfill({ json: { paper_id: "p15" } });
  }
  if (url.pathname === "/api/library" && url.searchParams.get("limit") === "3") {
    return route.fulfill({ json: { items: url.searchParams.get("status") === "reading" ? [libraryItem] : [] } });
  }
  if (url.pathname === "/api/qa/threads/previous/messages") {
    if (route.request().method() === "GET") return route.fulfill({ json: messages });
    receivedAsk = route.request().postDataJSON();
    await holdAsk;
    const question = { ...receivedAsk, id: "q1", paper_id: null, created_at: "2026-11-19T02:00:00Z" };
    messages = [{ thread_id: thread.id, state: "done", question, answer: {
      id: "a1", statements: [{ text: "请核对采样分组。", citations: [], note_citations: [], mentioned_paper_ids: [], inference: true }], model: "测试模型",
    } }];
    return route.fulfill({ json: messages[0] });
  }
  if (url.pathname.startsWith("/api/")) {
    return Object.hasOwn(mocks, url.pathname) ? route.fulfill({ json: mocks[url.pathname] }) : route.fulfill({ status: 404, json: { detail: "测试数据未提供此项" } });
  }
  const file = url.pathname.startsWith("/assets/") ? path.join(root, url.pathname) : path.join(root, "index.html");
  return fs.existsSync(file) ? route.fulfill({ path: file }) : route.abort();
}

async function checkEntryPoints(page) {
  await page.getByRole("tab", { name: /每日推荐/ }).click();
  await page.locator(".pcard-score .score").first().waitFor();
  assert.deepEqual(await page.locator(".pcard-score .score").allTextContents(), ["91/100", "83/100", "72/100"]);
  const card = page.locator(".pcard").filter({ has: page.getByRole("button", { name: paper.title, exact: true }) });
  await card.getByRole("button", { name: "为这篇补 PDF" }).click();
  const attach = page.getByRole("dialog");
  await attach.locator("input[type=file]").setInputFiles({
    name: "supplement.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7\nworkspace-fixture"),
  });
  await attach.getByRole("button", { name: "添加到这篇论文" }).click();
  await attach.waitFor({ state: "hidden" });
  assert.equal(receivedPdf.id, paper.paper_id);
  assert.match(receivedPdf.body.toString(), /^%PDF-1\.7/);
  await page.getByRole("link", { name: "文库", exact: true }).click();
  await page.getByRole("button", { name: /^已读/ }).click();
  await page.getByRole("searchbox", { name: "筛选文库" }).fill("study 15");
  await page.getByRole("button", { name: paper.title, exact: true }).click();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await page.getByRole("searchbox", { name: "筛选文库" }).waitFor();
  assert.equal(await page.getByRole("searchbox", { name: "筛选文库" }).inputValue(), "study 15");
  assert.equal(await page.getByRole("button", { name: /^已读/ }).getAttribute("aria-pressed"), "true");
  await page.getByRole("link", { name: "知识库", exact: true }).click();
  await page.getByRole("tab", { name: "笔记", exact: true }).click();
  await page.getByRole("searchbox", { name: "查笔记" }).fill("采样策略");
  await page.getByRole("link", { name: `《${paper.title}》` }).click();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await page.getByRole("searchbox", { name: "查笔记" }).waitFor();
  assert.equal(await page.getByRole("searchbox", { name: "查笔记" }).inputValue(), "采样策略");
  await page.getByRole("button", { name: "搜索", exact: true }).click();
  await page.getByRole("searchbox", { name: "搜索", exact: true }).fill("study");
  await page.getByRole("option", { name: new RegExp(paper.title) }).click();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await page.getByRole("option", { name: new RegExp(paper.title), selected: true }).waitFor();
  assert.equal(await page.getByRole("searchbox", { name: "搜索", exact: true }).inputValue(), "study");
  await page.keyboard.press("Escape");
  await page.getByRole("link", { name: "今天", exact: true }).click();
  await page.getByRole("button", { name: "开始复习" }).click();
  await page.getByRole("button", { name: /退出复习/ }).click();
  await page.getByRole("heading", { name: "今天", exact: true }).waitFor();
}

async function checkAssistant(page) {
  const navigation = page.getByRole("button", { name: "主导航", exact: true });
  const assistantButton = page.getByRole("button", { name: "阅读助手", exact: true });
  const assistant = page.getByRole("complementary", { name: "阅读助手" });
  await assistantButton.click();
  await assistant.getByRole("button", { name: new RegExp(note.annotation.body) }).click();
  const composer = assistant.getByRole("textbox", { name: "提问" });
  assert.match(await composer.inputValue(), /要复核方法对照的采样策略/);
  assert.equal(await assistant.getByRole("combobox", { name: "切换会话" }).inputValue(), "previous");
  await navigation.click();
  await assistant.waitFor();
  assert.equal(await navigation.getAttribute("aria-expanded"), "false");
  await navigation.click();
  await composer.fill("确认采样策略");
  await assistant.getByRole("button", { name: "发送", exact: true }).click();
  await page.getByRole("region", { name: "正在提交的问题" }).getByText("确认采样策略").waitFor();
  releaseAsk();
  await assistant.getByText("请核对采样分组。").waitFor();
  assert.equal(receivedAsk.text, "确认采样策略");

  await page.getByRole("link", { name: "文库", exact: true }).click();
  const info = page.getByText("出版信息", { exact: true });
  await info.click();
  await page.getByText("JCR 2025", { exact: true }).waitFor();
  await page.getByText("来源 · Fixture Library", { exact: true }).waitFor();
  await page.getByRole("main").getByRole("button", { name: paper.title, exact: true }).click();
  await page.getByRole("tab", { name: "全库问答" }).click();
  await page.getByText("请核对采样分组。").waitFor();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await assistant.waitFor();

  await page.setViewportSize({ width: 390, height: 844 });
  await assistant.waitFor({ state: "hidden" });
  await assistantButton.click();
  await assistant.waitFor();
  assert.equal(await assistant.evaluate(el => getComputedStyle(el).position), "fixed");
  await page.keyboard.press("Escape");
  await assistant.waitFor({ state: "hidden" });
  assert.equal(await assistantButton.evaluate(el => el === document.activeElement), true);
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(5000);
    await page.route("**/*", intercept);
    await page.goto(origin + "/topics/t");
    await page.getByText("最近一轮去重候选").waitFor();
    await page.getByText("比较方法 · 尚无核验原文").waitFor();
    assert.equal(await page.getByText("OpenAlex API", { exact: true }).isVisible(), false);
    await page.getByText("最近一轮检索记录").click();
    await page.getByText("OpenAlex API", { exact: true }).waitFor();
    await page.getByText("198 条", { exact: true }).first().waitFor();
    await page.getByRole("tab", { name: "对比与综述" }).click();
    const row = page.getByRole("row").filter({ has: page.getByRole("link", { name: rows[15].title, exact: true }) });
    await row.scrollIntoViewIfNeeded();
    const before = await row.boundingBox();
    const height = before.height;
    await row.getByRole("link").click();
    await page.getByRole("button", { name: "返回", exact: true }).click();
    await page.getByRole("tab", { selected: true }).waitFor();
    assert.equal(await page.getByRole("tab", { selected: true }).textContent(), "对比与综述", "返回应恢复来源页签");
    await row.waitFor();
    await page.waitForFunction(y => {
      const node = document.querySelector('a[href="/papers/p15"]')?.closest("tr");
      return node && Math.abs(node.getBoundingClientRect().top - y) < 6;
    }, before.y);
    assert.ok(height < 150, "长方法文本默认折叠，实际行高 " + height);
    await row.getByRole("button", { name: "展开详情" }).click();
    assert.ok((await row.boundingBox()).height > height, "展开应显示完整方法");
    await row.getByRole("button", { name: "收起详情" }).click();
    await page.reload();
    await page.getByRole("tab", { name: "对比与综述", selected: true }).waitFor();
    await row.waitFor();
    await row.getByRole("link").click();
    await page.goBack();
    await page.getByRole("tab", { name: "对比与综述", selected: true }).waitFor();
    console.log("PASS 返回页签和原行、浏览器后退、刷新、长文本默认行高", height);
    await checkEntryPoints(page);
    console.log("PASS 每日推荐顺序、定向上传、文库筛选、笔记、搜索、复习返回");
    await checkAssistant(page);
    console.log("PASS 双栏独立开关、窄屏抽屉、笔记带入、即时回显、跨阅读器会话、出版详情");
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
