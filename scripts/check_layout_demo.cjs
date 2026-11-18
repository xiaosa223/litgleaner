const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const { join } = require("node:path");
const { chromium } = require("playwright");

const demo = join(__dirname, "..", "docs/experiments/2026-11-18-layout-demo/index.html");
const url = pathToFileURL(process.argv[2] ?? demo).href;

(async () => {
  const browser = await chromium.launch({ args: ["--single-process"] });
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
    await page.route("https://**/*", route => route.abort());
    let failed = 0;
    async function check(label, run) {
      try {
        await run();
        console.log("PASS", label);
      } catch (error) {
        failed++;
        console.log("FAIL", label, error.message);
      }
    }
    const heading = () => page.locator(".wb-insp h2").textContent({ timeout: 1000 });
    const selectPage = name => page.locator(`#page-seg [data-page="${name}"]`).click();
    const mode = name => page.locator(`#mode-seg [data-mode="${name}"]`).click();
    const openTopic = async name => {
      const row = page.locator("tbody tr").filter({ hasText: name });
      await row.hover();
      await row.getByRole("button", { name: "打开" }).click();
    };

    await check("search retains the same focused input through sequential typing", async () => {
      await page.goto(url);
      const search = page.getByPlaceholder("筛选课题或目标…");
      await search.evaluate(node => window.initialSearch = node);
      await search.pressSequentially("rflymad");
      assert.equal(await search.inputValue(), "rflymad");
      assert.ok(await search.evaluate(node => node === window.initialSearch && node === document.activeElement));
      assert.equal(await page.locator("tbody tr").count(), 1);
      assert.equal(await heading(), "rflymad数据集");
      await search.fill('"<没有结果>');
      assert.equal(await page.locator("tbody tr").count(), 0);
      assert.equal(await heading(), "暂无匹配课题");
      await selectPage("library");
      await selectPage("topics");
      assert.equal(await search.inputValue(), '"<没有结果>');
    });
    await check("same selected topic and route titles in both layout modes", async () => {
      await page.goto(url);
      await openTopic("rflymad数据集");
      const denseTitle = await page.locator("#screen h1").textContent();
      const densePapers = await page.locator("tbody tr[aria-selected] .cell-serif").allTextContents();
      assert.equal(denseTitle, "rflymad数据集");
      assert.equal(densePapers.length, 3);
      assert.equal(await heading(), densePapers[0]);
      await mode("legacy");
      assert.equal(await page.locator("#screen h1").textContent(), denseTitle);
      const legacyPapers = await page.locator("#screen h3").allTextContents();
      assert.deepEqual(legacyPapers.sort(), densePapers.sort());
      await mode("dense");
      await page.getByRole("tab", { name: /检索词/ }).click();
      assert.equal(await page.locator(".grid-edit input").count(), 0);
      await selectPage("topics");
      await openTopic("演示主题");
      await page.getByRole("tab", { name: /阅读路线/ }).click();
      assert.equal(await heading(), "暂无匹配论文");
    });
    await check("inspectors select visible rows on topic, Today, Library and Knowledge filters", async () => {
      await page.goto(url);
      await page.getByRole("button", { name: /已暂停/ }).click();
      assert.match(await heading(), /睡眠图/);
      await selectPage("today");
      await page.getByRole("button", { name: /待读/ }).click();
      const today = page.locator('tr[aria-selected="true"] .cell-serif');
      assert.equal(await today.count(), 1);
      assert.equal(await heading(), await today.textContent());
      await page.evaluate(() => setSt({ todayFilter: "missing" }));
      assert.equal(await heading(), "暂无匹配论文");
      await selectPage("library");
      await page.getByRole("button", { name: /放弃/ }).click();
      const library = page.locator('tr[aria-selected="true"] .cell-serif');
      assert.equal(await library.count(), 1);
      assert.equal(await heading(), await library.textContent());
      await page.evaluate(() => setSt({ libFilter: "missing" }));
      assert.equal(await heading(), "暂无匹配论文");
      await selectPage("knowledge");
      await page.getByRole("button", { name: /已掌握/ }).click();
      const concept = page.locator('tr[aria-selected="true"] b');
      assert.equal(await concept.count(), 1);
      assert.equal(await heading(), await concept.textContent());
      await page.evaluate(() => setSt({ kbFilter: "missing" }));
      assert.equal(await heading(), "暂无匹配概念");
    });
    await check("URL rejects invalid parameters and preserves supported values", async () => {
      await page.goto(url + "?page=__proto__&mode=unknown&tab=bad");
      assert.equal(await page.locator("body").getAttribute("data-mode"), "dense");
      assert.equal(await page.locator("#screen h1").textContent({ timeout: 1000 }), "课题");
      await selectPage("topicDetail");
      assert.match(await page.getByRole("tab", { selected: true }).textContent(), /阅读路线/);
      for (const tab of ["query", "survey"]) {
        await page.goto(url + `?page=topicDetail&mode=dense&tab=${tab}`);
        assert.match(await page.getByRole("tab", { selected: true }).textContent(), tab === "query" ? /检索词/ : /调研轮次/);
      }
      await page.goto(url + "?page=topicDetail&mode=legacy&tab=bad");
      assert.match(await page.locator('#screen button[aria-selected="true"]').textContent(), /阅读路线/);
    });
    await check("fixture totals are labeled consistently at desktop and narrow viewports", async () => {
      for (const width of [1366, 600]) {
        await page.setViewportSize({ width, height: 768 });
        for (const [name, expected] of [
          ["topics", "样例数据 · 10 个课题"],
          ["today", "样例数据 · 7 个跟踪课题 · 10 篇待看论文"],
          ["topicDetail", "样例数据 · 7 篇路线论文 · 12 条检索词 · 6 条术语"],
          ["library", "样例数据 · 16 篇论文"],
          ["knowledge", /^样例数据 · 12 个概念 · \d+ 条笔记与高亮$/],
        ]) {
          await page.goto(url + "?page=" + name);
          for (const layout of ["dense", "legacy"]) {
            await mode(layout);
            const stat = await page.locator("#demo-stat").textContent();
            if (expected instanceof RegExp) assert.match(stat, expected);
            else assert.equal(stat, expected);
          }
        }
      }
    });
    process.exitCode = failed ? 1 : 0;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
