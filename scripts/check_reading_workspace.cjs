const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

const root = process.argv[2] ?? path.resolve(__dirname, "../src/litgleaner/server/static");
const origin = "http://127.0.0.1:18765";
const unpairedOrigin = "http://127.0.0.1:18766";
const publisher = "https://ieeexplore.ieee.org";
const articlePath = "/document/11689695";
const articleDoi = "10.1000/Study(1)#abstract";
const resolver = "https://doi.org/10.1000/Study(1)%23abstract";
const topic = { id: "t", name: "阅读工作区走查", goals: [{ id: "g1", text: "比较方法" }, { id: "g2", text: "比较不同数据集里的特征提取方法及适用条件" }], terms: 2, status: "active" };
const rows = Array.from({ length: 40 }, (_, i) => ({
  paper_id: "p" + i, title: "Methods and datasets for reproducible research on long document comparisons: study " + i,
  reading_value: 80, extraction: { method: { text: "样本分组与对照方法。".repeat(40) }, datasets: "数据集 A", results: "实验结果。" },
  extraction_stale: false, score_stale: false, has_pdf: i !== 15, goal_links: [], goals: {},
}));
const goalLink = { goal_id: "g2", reuse: "比较特征提取方法在不同数据集上的表现。", verified: false, quote: null, page: null };
const routePapers = [rows[15], rows[16]].map(row => ({
  ...row, goal_links: [goalLink], topic_citations: 0, provisional: false, reading_status: "reading",
}));
const mocks = {
  "/api/topics": [topic], "/api/inbox": { reading: [], queued: [], recommended: [], recommendation_counts: { t: 3 }, recommendation_total: 0, topics: [topic] },
  "/api/topics/t/survey/rounds": [{
    number: 1, candidates: 120, new_papers: 60, new_passed: 10, coverage: 10 / 120, cost_usd: 0,
    next_recommended: false, sources: [{ source: "openalex", mode: "recent", fetched: 198, truncated: true, error: null }],
    uncovered: ["openalex/recent 达到来源或调研上限，未覆盖剩余结果"],
  }],
  "/api/topics/t/survey/goals": { g1: 0 },
  "/api/topics/t/survey/venues": {
    total: 3, with_metrics: 2, preprints: 1,
    items: [{ name: "IEEE Internet of Things Journal", count: 2, tier: "中科院 一区", preprint: false }, { name: "arXiv", count: 1, tier: null, preprint: true }],
  },
  "/api/topics/t/reading-route": { total: 2, groups: [{ kind: "recent", papers: routePapers }], ungrouped: [] },
  "/api/topics/t/map": { total_papers: 2, new_paper_ids: [], ungrouped: [], result: {
    groups: [{ name: "数据集方法", description: "方法分组", paper_ids: routePapers.map(paper => paper.paper_id) }],
    warnings: [], model: "测试模型", created_at: "2026-11-19",
  } },
  "/api/topics/t/comparison-table": { rows, total: rows.length },
  "/api/session": { csrf_token: "test-only" },
  "/api/knowledge/summary": { due: 1, tomorrow: 0 },
  "/api/knowledge/review": { items: [], due: 0, limit: 10 },
  "/api/surveys/active": [],
};
const shortlist = [91, 83, 72].map((score, index) => ({
  ...rows[index + 14], score, authors: [], goal_links: [goalLink], topic_id: "t", topic_name: topic.name,
  reading_status: index === 2 ? "reading" : null,
}));
const publication = {
  name: "Test Journal", issn: "2041-1723", publisher: "Test Publisher", indexes: ["SCIE"],
  tier: null, impact_factor: null, metrics: [
    { system: "JCR", year: 2025, subject: "Robotics", tier: "Q1", impact_factor: 4.2, source: "Fixture Library" },
  ],
};
const paper = {
  ...rows[15], authors: [], doi: articleDoi, identifiers: { doi: articleDoi }, annotations: [], assessments: {}, has_pdf: false,
  has_document: false, reading: null, venue: "Test Journal", published_at: "2025-10-01", publication,
};
const readerPath = "/api/papers/reader-pdf";
const readerPaper = {
  ...paper, paper_id: "reader-pdf", title: "Embedded title from the PDF", has_pdf: true, has_document: true,
  fulltext_status: "parsed", extraction: null, publication: null, venue: null, published_at: null,
};
const metadata = { paper_id: readerPaper.paper_id, pending: true, corrected: {}, title_suggestion: "A paper for layout testing" };
const source = "This paragraph compares the two PDF pages in the reader.";
const translation = "这段文字用来检查阅读器的两张 PDF 页面是否对齐。";
mocks[readerPath] = readerPaper;
mocks[readerPath + "/open"] = { status: "reading", position: null };
mocks[readerPath + "/metadata"] = metadata;
mocks[readerPath + "/document"] = {
  quality: "pdf_text", body_start: 0,
  blocks: [{ index: 0, kind: "text", text: source, page: 0, bbox: [90, 90, 790, 155], caption: null, translatable: true }],
};
mocks[readerPath + "/translations"] = [
  { index: 0, sources: [source], sentences: [translation], verified: true, cached: true, stale: false, problems: [] },
];
mocks["/api/costs"] = { month_usd: 0, paper_usd: null };

function readerPdf() {
  const content = `BT /F1 12 Tf 56 720 Td (${source}) Tj ET\n`;
  const page = "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    page,
    page,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${content.length} >>\nstream\n${content}endstream`,
  ];
  let body = "%PDF-1.4\n";
  const offsets = objects.map((object, index) => {
    const offset = body.length;
    body += `${index + 1} 0 obj\n${object}\nendobj\n`;
    return String(offset).padStart(10, "0") + " 00000 n \n";
  });
  return Buffer.from(body + `xref\n0 7\n0000000000 65535 f \n${offsets.join("")}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${body.length}\n%%EOF\n`);
}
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
let browserUploadHold;
let stalledResource;
let holdPublisherLoad = false;
let receivedAsk;
let releaseAsk;
const holdAsk = new Promise(resolve => { releaseAsk = resolve; });

const pairedIdentity = "a".repeat(40);

async function intercept(route) {
  const url = new URL(route.request().url());
  if (url.pathname === "/api/instance") {
    return route.fulfill({ json: { instance_id: url.origin === origin ? pairedIdentity : "b".repeat(40) } });
  }
  if (url.origin === unpairedOrigin) return url.pathname === "/api/papers/p15"
    ? route.fulfill({ json: paper }) : route.fulfill({ contentType: "text/html", body: "Another local application" });
  if (url.href === resolver) return route.fulfill({ contentType: "text/html", body: `<meta http-equiv="refresh" content="0; url=${publisher}${articlePath}">` });
  if (url.origin === publisher) {
    if (!(await route.request().headerValue("cookie"))?.includes("campus_session=authorized")) {
      return url.pathname === articlePath
        ? route.fulfill({ contentType: "text/html", body: "Institutional sign-in required" })
        : route.fulfill({ status: 403 });
    }
    if (url.pathname === articlePath) return route.fulfill({ contentType: "text/html", body: `<div class="stats-document-abstract-doi"><a href="${resolver}">${articleDoi}</a></div><a href="/stamp/stamp.jsp?tp=&amp;arnumber=11689695">PDF</a><a href="/pdf">Download PDF</a>${holdPublisherLoad ? '<img src="/slow-image">' : ''}` });
    if (url.pathname === "/slow-image") {
      await new Promise(resolve => { stalledResource = resolve; });
      return route.abort().catch(() => {});
    }
    if (url.pathname === "/pdf" || (url.pathname === "/stampPDF/getPDF.jsp" && url.searchParams.get("arnumber") === "11689695")) return route.fulfill({ contentType: "application/pdf", headers: { "Content-Disposition": 'attachment; filename="institutional.pdf"' }, body: readerPdf() });
  }
  if (url.origin !== origin) return route.abort();
  if (url.pathname === readerPath + "/pdf") return route.fulfill({ body: readerPdf(), contentType: "application/pdf" });
  if (url.pathname === readerPath + "/metadata" && route.request().method() === "PUT") {
    metadata.corrected = route.request().postDataJSON();
    readerPaper.title = metadata.corrected.title;
    return route.fulfill({ json: metadata });
  }
  if (url.pathname === readerPath + "/reading") return route.fulfill({ status: 204 });
  if (url.pathname === "/api/inbox/files") {
    receivedPdf = { id: url.searchParams.get("paper_id"), doi: url.searchParams.get("browser_doi"), body: route.request().postDataBuffer() };
    if (receivedPdf.doi && browserUploadHold) await browserUploadHold;
    if (receivedPdf.doi) paper.has_pdf = true;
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

async function checkUnpairedOrigin(context) {
  const other = await context.newPage();
  try {
    await other.goto(unpairedOrigin);
    const result = await other.evaluate(() => new Promise((resolve) => {
      const requestId = crypto.randomUUID();
      window.addEventListener("message", (event) => {
        if (event.data?.from === "litgleaner-extension" && event.data.requestId === requestId) resolve(event.data.type);
      });
      window.postMessage({ from: "litgleaner-app", type: "prepare", paperId: "p15", requestId }, location.origin);
      setTimeout(() => resolve("no-response"), 3000);
    }));
    assert.equal(result, "prepare-failed", "未配对的本机端口不能创建出版社下载任务");
    assert.equal(context.pages().length, 2, "未配对的本机端口不能打开出版社标签页");
  } finally {
    await other.close();
  }
}

async function checkEntryPoints(page) {
  await page.getByRole("tab", { name: /每日推荐/ }).click();
  await page.locator(".pcard-score .score").first().waitFor();
  assert.deepEqual(await page.locator(".pcard-score .score").allTextContents(), ["91/100", "83/100", "72/100"]);
  const card = page.locator(".pcard").filter({ has: page.getByRole("button", { name: paper.title, exact: true }) });
  await card.getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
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
  await page.locator(".prow").getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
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

async function checkRouteAndMapPdfStatus(page) {
  await page.getByRole("tab", { name: "阅读路线" }).click();
  const missing = page.locator(".route-item").filter({ hasText: rows[15].title });
  await missing.getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
  assert.equal(await missing.getByRole("button", { name: "为这篇补 PDF" }).count(), 1);
  const available = page.locator(".route-item").filter({ hasText: rows[16].title });
  assert.equal(await available.getByText("未找到 PDF 原文").count(), 0);
  assert.equal(await available.getByRole("button", { name: "为这篇补 PDF" }).count(), 0);
  const goal = missing.locator(".goal-ref").filter({ hasText: "目标 2" });
  assert.equal(await goal.getAttribute("title"), topic.goals[1].text);
  assert.equal(await missing.locator(".route-why .badge").count(), 0);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok((await goal.boundingBox()).width < 65, "窄屏也不应让目标标签挤掉正文");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("tab", { name: "课题地图" }).click();
  const mapMissing = page.locator(".map-card li").filter({ hasText: rows[15].title });
  await mapMissing.getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
  assert.equal(await mapMissing.getByRole("button", { name: "为这篇补 PDF" }).count(), 1);
  assert.equal(await page.locator(".map-card li").filter({ hasText: rows[16].title }).getByText("未找到 PDF 原文").count(), 0);
}

async function checkSurveyPdfStatus(page) {
  const run = { run_id: "pdf-status", status: "pending", rounds: [], progress: {
    iteration: 1, rounds: 1, candidates: 2, collected: true, stages: [],
    papers: routePapers.map(paper => ({
      paper_id: paper.paper_id, title: paper.title, note: null, score: null, fulltext_source: null,
      stage: "acquire", state: paper.has_pdf ? "waiting" : "done", pdf_missing: !paper.has_pdf,
    })),
  } };
  mocks["/api/topics/t/survey/runs/pdf-status"] = run;
  await page.evaluate(() => localStorage.setItem("survey-run:t", "pdf-status"));
  await page.goto(origin + "/topics/t");
  const paperRow = page.getByRole("button", { name: new RegExp(rows[15].title) });
  await paperRow.getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
  assert.equal(await paperRow.getAttribute("aria-expanded"), "false");
  const waiting = page.getByRole("button", { name: new RegExp(rows[16].title) });
  assert.equal(await waiting.getByText("未找到 PDF 原文").count(), 0);
  await paperRow.click();
  await page.context().addCookies([{ name: "campus_session", value: "authorized", url: publisher, httpOnly: true, secure: true, sameSite: "None" }]);
  await page.getByRole("button", { name: "为这篇补 PDF" }).click();
  const automatic = page.getByRole("dialog");
  holdPublisherLoad = true;
  let releaseBrowserUpload;
  browserUploadHold = new Promise(resolve => { releaseBrowserUpload = resolve; });
  try {
    await Promise.all([
      page.waitForRequest(request => request.method() === "POST" && request.url().includes("browser_doi="), { timeout: 8000 }),
      automatic.getByRole("button", { name: "用当前浏览器下载" }).click(),
    ]);
    assert.equal(await automatic.getByRole("button", { name: "取消", exact: true }).count(), 0, "上传发出后不得再声称可取消");
    assert.equal(await automatic.getByRole("button", { name: "关闭", exact: true }).count(), 0, "上传发出后不得通过关闭误以为撤销");
    await page.keyboard.press("Escape");
    assert.equal(await automatic.isVisible(), true);
    releaseBrowserUpload();
    await automatic.waitFor({ state: "hidden", timeout: 8000 }).catch(async error => {
      throw new Error(`当前浏览器在出版社资源尚未加载完成时没有自动回传 PDF：${await automatic.getByRole("status").allTextContents()}`, { cause: error });
    });
    assert.equal(typeof stalledResource, "function", "测试必须实际拦住出版社资源加载");
  } finally {
    holdPublisherLoad = false;
    releaseBrowserUpload();
    browserUploadHold = undefined;
    stalledResource?.();
  }
  assert.equal(receivedPdf.id, paper.paper_id);
  assert.equal(receivedPdf.doi, articleDoi);
  assert.deepEqual(receivedPdf.body, readerPdf());

  paper.has_pdf = false;
  receivedPdf = undefined;
  await page.context().clearCookies({ name: "campus_session" });
  await page.getByText("PDF 已补入，正在解析").waitFor();
  await page.getByRole("button", { name: "为这篇补 PDF" }).click({ timeout: 8000 });
  const [loginTab] = await Promise.all([
    page.context().waitForEvent("page", { timeout: 5000 }),
    automatic.getByRole("button", { name: "用当前浏览器下载" }).click(),
  ]);
  await loginTab.waitForURL(`${publisher}${articlePath}`);
  await automatic.getByText(/完成登录后会自动继续/).waitFor();
  assert.equal(receivedPdf, undefined);
  await Promise.all([
    loginTab.waitForEvent("close", { timeout: 3000 }),
    automatic.getByRole("button", { name: "取消", exact: true }).click(),
  ]);
  assert.equal(receivedPdf, undefined, "取消后不得回传 PDF");

  await page.getByRole("button", { name: "为这篇补 PDF" }).click();
  const [retryTab] = await Promise.all([
    page.context().waitForEvent("page", { timeout: 5000 }),
    automatic.getByRole("button", { name: "用当前浏览器下载" }).click(),
  ]);
  await retryTab.waitForURL(`${publisher}${articlePath}`);
  await automatic.getByText(/完成登录后会自动继续/).waitFor();
  await page.context().addCookies([{ name: "campus_session", value: "authorized", url: publisher, httpOnly: true, secure: true, sameSite: "None" }]);
  await retryTab.reload().catch(error => { if (!retryTab.isClosed()) throw error; });
  await automatic.waitFor({ state: "hidden", timeout: 8000 });
  assert.equal(receivedPdf.id, paper.paper_id);
  assert.deepEqual(receivedPdf.body, readerPdf());

  paper.has_pdf = false;
  await page.getByRole("button", { name: "为这篇补 PDF" }).click();
  const attach = page.getByRole("dialog");
  const link = attach.getByRole("link", { name: "打开论文官网" });
  assert.equal(await link.getAttribute("href"), resolver);
  assert.equal(await link.getAttribute("target"), "_blank");
  assert.equal(await link.getAttribute("rel"), "noopener noreferrer");
  const [article] = await Promise.all([page.context().waitForEvent("page", { timeout: 5000 }), link.click()]);
  article.setDefaultTimeout(5000);
  const downloadLink = article.getByRole("link", { name: "Download PDF" });
  await downloadLink.waitFor();
  const [download] = await Promise.all([article.waitForEvent("download"), downloadLink.click()]);
  assert.equal(download.suggestedFilename(), "institutional.pdf");
  await attach.locator("input[type=file]").setInputFiles({ name: download.suggestedFilename(), mimeType: "application/pdf", buffer: fs.readFileSync(await download.path()) });
  await attach.getByRole("button", { name: "添加到这篇论文" }).click();
  await attach.waitFor({ state: "hidden" });
  assert.equal(receivedPdf.id, paper.paper_id);
  assert.deepEqual(receivedPdf.body, readerPdf());
  Object.assign(run.progress.papers[0], { pdf_missing: false, fulltext_source: "user", stage: "parse" });
  await page.getByRole("link", { name: "打开阅读" }).waitFor({ timeout: 8000 });
  assert.equal(await page.getByRole("button", { name: "为这篇补 PDF" }).count(), 0);
  await article.close();
  await page.evaluate(() => localStorage.removeItem("survey-run:t"));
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
  await page.getByRole("tab", { name: "问答" }).click();
  const askScope = page.getByRole("group", { name: "问答范围" });
  if (await askScope.count()) await askScope.getByRole("button", { name: "全库" }).click();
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

async function checkCodexPanel(page) {
  const session = "a".repeat(32);
  const idle = { items: [], approvals: [], running: false, can_control: false, status: "idle", notice: null };
  let view = idle;
  let submission;
  mocks["/api/settings/agents"] = {
    selected: null, agents: [{ id: "codex", name: "Codex", installed: true, supported: true, enabled: true, selected: false }],
  };
  mocks["/api/agent/models"] = [
    { id: "native-model", label: "Native model", default: true, effort: "low", efforts: ["low", "high"], images: true },
  ];
  mocks["/api/agent/sessions"] = { id: session };
  await page.route("**/api/agent/**", async route => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === "/api/agent/turn") {
      submission = route.request().postDataJSON();
      view = {
        ...idle, running: true, can_control: true, status: "inProgress",
        items: [{ id: "progress", kind: "mcpToolCall", text: "search_library", status: "inProgress" }],
        approvals: [{ id: "9", allow: false, detail: "test permission", method: "command" }],
      };
      return route.fulfill({ status: 202, json: view });
    }
    if (pathname.endsWith("/approvals/9")) {
      assert.deepEqual(route.request().postDataJSON(), { accept: false });
      view = { ...view, approvals: [] };
      return route.fulfill({ status: 204 });
    }
    if (pathname.endsWith("/stop")) {
      view = {
        ...idle, status: "interrupted",
        items: [{ id: "answer", kind: "agentMessage", text: "测试会话已保留。", status: "completed" }],
      };
      return route.fulfill({ status: 204 });
    }
    if (pathname.endsWith(session)) return route.fulfill({ json: view });
    return route.fallback();
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(origin + "/papers/reader-pdf");
  await page.getByRole("tab", { name: "问答" }).click();
  const panel = page.getByRole("complementary", { name: "阅读助手" });
  await panel.getByRole("button", { name: "Codex", exact: true }).click();
  const model = panel.getByRole("combobox", { name: "Codex 模型" });
  await model.locator('option[value="native-model"]').waitFor({ state: "attached" });
  await panel.getByRole("combobox", { name: "思考强度" }).selectOption("high");
  await panel.locator('.codex-panel input[type="file"]').setInputFiles({ name: "sample.pdf", mimeType: "application/pdf", buffer: readerPdf() });
  await panel.getByText("sample.pdf", { exact: true }).waitFor();
  await panel.getByRole("textbox", { name: "提问" }).fill("请查这篇论文的实验结果");
  await panel.getByRole("button", { name: "发送", exact: true }).click();
  await panel.getByText("工具调用 · 进行中", { exact: true }).waitFor();
  await panel.getByRole("button", { name: "拒绝", exact: true }).click();
  await panel.getByRole("button", { name: "停止回合" }).click();
  await panel.getByText("测试会话已保留。", { exact: true }).waitFor();
  assert.equal(submission.model, "native-model");
  assert.equal(submission.effort, "high");
  assert.equal(submission.paper_id, "reader-pdf");
  assert.equal(submission.attachments[0].suffix, "pdf");
  assert.equal(submission.attachments[0].content, readerPdf().toString("base64"));

  await page.reload();
  await panel.getByText("测试会话已保留。", { exact: true }).waitFor();
  assert.equal(await panel.getByRole("combobox", { name: "Codex 会话" }).inputValue(), session);
  await page.setViewportSize({ width: 390, height: 844 });
  const narrowToggle = page.getByRole("button", { name: "阅读助手", exact: true });
  await panel.waitFor({ state: "hidden" });
  await narrowToggle.click();
  const composer = panel.locator(".codex-panel .chat-composer");
  await composer.waitFor();
  assert.ok(await composer.evaluate(node => node.scrollWidth <= node.clientWidth), "窄屏 Codex 底栏应完整显示");
  await panel.getByRole("button", { name: "问答", exact: true }).click();
  await panel.getByRole("combobox", { name: "切换会话" }).waitFor();
}

async function checkPdfReader(page) {
  await page.setViewportSize({ width: 1334, height: 900 });
  await page.goto(origin + "/papers/reader-pdf");
  await page.getByRole("button", { name: "并排", exact: true }).click();
  const edit = page.getByRole("button", { name: "补全信息" });
  await edit.waitFor();
  assert.doesNotMatch(await page.locator(".reader-metadata").innerText(), /文件名/);
  const original = page.locator('.page[data-p="0"]');
  const translated = page.getByLabel("第 1 页译文");
  await translated.getByText(translation).waitFor();
  const viewport = page.locator(".pdf-viewport");
  const [reader, left, right, button] = await Promise.all(
    [page.locator("main.doc"), original, translated, edit].map(locator => locator.boundingBox()),
  );
  assert.ok(left.width >= reader.width * 0.44,
    `待补标题时每张并排 PDF 应占正文宽度至少 44%，实际页宽 ${left.width}px / 正文 ${reader.width}px。检查提示与 PDF 是否共用横向布局。`);
  assert.ok(Math.abs(left.width - right.width) <= 1 && Math.abs(left.y - right.y) <= 1, "原文与译文应同宽并顶部对齐");
  assert.ok(button.y + button.height <= left.y, "补全信息入口应在 PDF 上方");
  assert.ok(left.x >= reader.x && right.x + right.width <= reader.x + reader.width + 1,
    `适宽时两页应完整落在正文内，实际译文右边缘 ${right.x + right.width}px / 正文右边缘 ${reader.x + reader.width}px。检查并排缩放留白。`);

  await viewport.hover();
  await page.mouse.wheel(0, 900);
  await page.waitForFunction(() => document.querySelector(".pdf-viewport").scrollTop > 100);
  await edit.click();
  const dialog = page.getByRole("dialog");
  const titleField = dialog.getByRole("textbox", { name: "标题", exact: true });
  assert.equal(await titleField.inputValue(), metadata.title_suggestion);
  await titleField.fill("Updated paper title");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await edit.waitFor({ state: "hidden" });
  await page.locator("header.bar").getByText("Updated paper title").waitFor();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "覆盖", pressed: true }).waitFor();
  await translated.waitFor({ state: "hidden" });
  assert.equal(await page.getByRole("button", { name: "并排", exact: true }).count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
}

(async () => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "litgleaner-browser-e2e-"));
  let context;
  try {
    context = await chromium.launchPersistentContext(profile, {
      channel: process.env.LITGLEANER_BROWSER || "chrome",
      executablePath: process.env.CHROME_BIN || undefined,
      headless: false,
      ignoreDefaultArgs: ["--disable-extensions"],
      args: ["--enable-unsafe-extension-debugging"],
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    const cdp = await context.browser().newBrowserCDPSession();
    const { id: extensionId } = await cdp.send("Extensions.loadUnpacked", { path: path.resolve(__dirname, "../web/browser-extension") });
    const extension = context.serviceWorkers().find(worker => worker.url().startsWith(`chrome-extension://${extensionId}/`))
      || await context.waitForEvent("serviceworker", { predicate: worker => worker.url().startsWith(`chrome-extension://${extensionId}/`) });
    const page = context.pages()[0];
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(5000);
    await page.context().route("**/*", intercept);
    if (process.argv.includes("--codex-only")) {
      await checkCodexPanel(page);
      assert.deepEqual(errors, []);
      console.log("PASS Codex 原生侧栏、附件与思考档位、审批、停止、刷新恢复");
      return;
    }
    await extension.evaluate(identity => chrome.storage.local.set({ "paired-app-identity": identity }), pairedIdentity);
    await checkUnpairedOrigin(context);
    await page.goto(origin + "/topics/t");
    await page.getByText("最近一轮去重候选").waitFor();
    await page.getByText("比较方法 · 尚无核验原文").waitFor();
    assert.equal(await page.getByText("OpenAlex API", { exact: true }).isVisible(), false);
    await page.getByRole("region", { name: "这些论文发在哪里" }).getByText("IEEE Internet of Things Journal").waitFor();
    await page.getByText("检索细节：用了哪些数据源").click();
    await page.getByText("OpenAlex API", { exact: true }).waitFor();
    await page.getByText("198 条", { exact: true }).first().waitFor();
    await checkRouteAndMapPdfStatus(page);
    await page.getByRole("tab", { name: "对比与综述" }).click();
    const row = page.getByRole("row").filter({ has: page.getByRole("link", { name: rows[15].title, exact: true }) });
    await row.getByText("未找到 PDF 原文", { exact: true }).waitFor({ timeout: 2000 });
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
    await checkCodexPanel(page);
    console.log("PASS Codex 原生侧栏、附件与思考档位、审批、停止、刷新恢复");
    await checkPdfReader(page);
    console.log("PASS 待补标题时 PDF 并排等宽、同步滚动、补全标题、窄屏切回覆盖");
    await checkSurveyPdfStatus(page);
    console.log("PASS 无需打开扩展，直接复用学校会话完成下载和回传；手动补入仍可用");
    assert.deepEqual(errors, []);
  } finally {
    await context?.close();
    fs.rmSync(profile, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
