const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const [launch, topicId, out = "."] = process.argv.slice(2);
if (!launch || !topicId) throw new Error("用法：node scripts/check_research_canvas.cjs <启动链接> <课题 ID> <截图目录>");
const origin = new URL(launch).origin;
const shot = (page, name) => page.screenshot({ path: path.join(out, name + ".png") });
const center = async (loc) => { const b = await loc.boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };

async function dragLine(page, fromNode, toPoint) {
  await fromNode.hover();
  const own = await center(fromNode);
  const side = Math.abs(toPoint.x - own.x) > Math.abs(toPoint.y - own.y) ? (toPoint.x < own.x ? "left" : "right") : (toPoint.y < own.y ? "top" : "bottom");
  const handle = fromNode.locator(".react-flow__handle-" + side);
  const h = await center(handle);
  await page.mouse.move(h.x, h.y);
  await page.mouse.down();
  await page.mouse.move((h.x + toPoint.x) / 2, (h.y + toPoint.y) / 2, { steps: 6 });
  await page.mouse.move(toPoint.x, toPoint.y, { steps: 6 });
  await page.mouse.up();
}

let current = null;

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await context.newPage();
  current = page;
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  const r = {};
  await page.goto(launch);
  await page.goto(origin + "/topics/" + encodeURIComponent(topicId) + "#desk");
  await page.getByPlaceholder("要想清楚的问题，例如：特征提取该走哪条路？").fill("在 RflyMAD 上做故障诊断，特征提取该走哪条路？");
  await shot(page, "r01-desk-tab");
  await page.getByRole("button", { name: "新建台面" }).click();
  await page.waitForURL(/\/canvases\//);
  await page.locator(".cv-sp").first().waitFor();
  r.shelf = await page.locator(".cv-sp").count();
  await shot(page, "r02-empty");

  for (let i = 0; i < 3; i++) {
    const item = page.locator(".cv-sp:not(.on)").first();
    await item.hover();
    await item.locator(".cv-sp-add").click();
    await page.waitForTimeout(250);
  }
  r.papers = await page.locator(".react-flow__node-paper").count();
  for (const paper of await page.locator(".react-flow__node-paper").all()) {
    if (await page.locator(".cv-peek").count()) await page.getByRole("button", { name: "关闭速览" }).click();
    await page.locator(".react-flow__pane").click({ position: { x: 30, y: 300 } });
    await paper.dblclick({ position: { x: 30, y: 60 } });
    await page.waitForTimeout(300);
    if (await page.locator(".cv-abstract").count()) break;
  }
  await page.locator(".cv-abstract").waitFor();
  const abs = await page.locator(".cv-abstract").boundingBox();
  await page.mouse.move(abs.x + 4, abs.y + 6);
  await page.mouse.down();
  await page.mouse.move(abs.x + abs.width - 20, abs.y + 40, { steps: 8 });
  await page.mouse.up();
  await page.locator(".cv-cut").click();
  await page.locator(".react-flow__node-excerpt").waitFor();
  r.excerpts = await page.locator(".react-flow__node-excerpt").count();
  await shot(page, "r03-excerpt");
  await page.getByRole("button", { name: "关闭速览" }).click();

  const pane = await page.locator(".react-flow__pane").boundingBox();
  await page.mouse.dblclick(pane.x + 240, pane.y + 200);
  await page.waitForFunction(() => document.activeElement?.classList.contains("cv-editing"));
  await page.keyboard.type("手工多尺度特征在按飞行划分时也站得住。");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  r.notes = await page.locator(".react-flow__node-note").count();

  const note = page.locator(".react-flow__node-note").first();
  await page.locator(".react-flow__pane").click({ position: { x: 30, y: 300 } });
  await page.keyboard.press("Shift+Digit1");
  await page.waitForTimeout(500);
  await dragLine(page, page.locator(".react-flow__node-excerpt").first(), await center(note));
  await page.locator(".cv-edgebar").waitFor();
  await page.keyboard.press("1");
  await page.waitForTimeout(250);
  r.edgeLabel = await page.locator(".cv-elabel").first().innerText();
  await shot(page, "r04-edge");

  await page.locator(".react-flow__pane").click({ position: { x: 30, y: 300 } });
  await note.click();
  await page.locator(".cv-bar button", { hasText: "结论" }).click();
  await page.waitForTimeout(300);
  r.checksAfterConclusion = await page.locator(".cv-checks").innerText();
  await shot(page, "r05-conclusion");

  await page.keyboard.press("r");
  await page.waitForTimeout(200);
  r.dimming = await page.locator(".cv-dimming").count();
  await shot(page, "r06-chain");
  await page.keyboard.press("Escape");

  const edgesBefore = await page.locator(".cv-elabel").count();
  await page.keyboard.press("ControlOrMeta+z");
  await page.waitForTimeout(400);
  r.undoTag = await note.locator(".cv-tag").innerText();
  await page.keyboard.press("ControlOrMeta+Shift+z");
  await page.waitForTimeout(400);
  r.redoTag = await note.locator(".cv-tag").innerText();

  await dragLine(page, note, { x: pane.x + 160, y: pane.y + pane.height - 140 });
  await page.waitForFunction(() => document.activeElement?.classList.contains("cv-editing"));
  await page.keyboard.type("Real 子集上的结论还缺。");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  r.pullOut = { notes: await page.locator(".react-flow__node-note").count(), edges: await page.locator(".cv-elabel").count(), edgesBefore };

  await page.getByRole("button", { name: "大纲", exact: true }).click();
  await page.locator(".cv-outline").waitFor();
  r.outline = await page.locator(".cv-ol-item").count();
  await shot(page, "r07-outline");
  await page.getByRole("button", { name: "画布", exact: true }).click();

  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  r.afterReload = { nodes: await page.locator(".react-flow__node").count(), edges: await page.locator(".cv-elabel").count() };
  await page.keyboard.down(process.platform === "darwin" ? "Meta" : "Control"); await page.mouse.move(pane.x + pane.width / 2, pane.y + pane.height / 2);
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, 120);
  await page.keyboard.up(process.platform === "darwin" ? "Meta" : "Control");
  await page.waitForTimeout(300);
  r.far = await page.locator(".cv-flow.cv-far").count();
  await shot(page, "r08-far");

  const phone = await context.newPage();
  await phone.setViewportSize({ width: 390, height: 760 });
  phone.on("pageerror", (e) => errors.push("phone: " + String(e)));
  await phone.goto(page.url());
  await phone.locator(".react-flow__node").first().waitFor();
  r.phoneOverflow = await phone.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  await shot(phone, "r09-390");
  r.errors = errors;
  await browser.close();
  console.log(JSON.stringify(r, null, 2));
  assert.equal(r.excerpts, 1, "摘句没有建成");
  assert.equal(r.edgeLabel.startsWith("支持"), true, "按 1 应把连线改为“支持”");
  assert.equal(r.afterReload.edges, r.pullOut.edges, "刷新后连线数应不变");
  assert.equal(r.papers, 3, "论文架加号应放上 3 篇");
  assert.equal(r.checksAfterConclusion.includes("结论都落到了原文"), true, "结论应能顺着连线追到摘句");
  assert.equal(r.dimming, 1, "按 R 应只看推理链");
  assert.equal(r.undoTag.startsWith("想法"), true, "撤销应把结论退回想法");
  assert.equal(r.redoTag.startsWith("结论"), true, "重做应恢复为结论");
  assert.equal(r.pullOut.edges, r.pullOut.edgesBefore + 1, "从卡片拖到空白处应新建想法并连上");
  assert.ok(r.outline >= 4, "大纲应展开结论的依据");
  assert.equal(r.far, 1, "缩小后应进入远景模式");
  assert.equal(r.phoneOverflow, false, "窄屏不应横向溢出");
  assert.deepEqual(errors, [], "页面不应有错误");
}

main().catch(async (e) => {
  if (current) await shot(current, "failure").catch(() => undefined);
  console.error(e);
  process.exit(1);
});
