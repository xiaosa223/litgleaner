const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const base = process.argv[2] || "http://127.0.0.1:8790/desk-demo/index.html";
const out = process.argv[3] || ".";
const shot = (page, name) => page.screenshot({ path: path.join(out, name + ".png") });
const center = async (loc) => { const b = await loc.boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2, b }; };

async function open(browser, { width = 1280, height = 720, theme = "light", query = "" } = {}) {
  const page = await browser.newPage({ viewport: { width, height }, colorScheme: theme });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto(base + query);
  await page.waitForTimeout(400);
  return { page, errors };
}
const count = (page, sel) => page.locator(sel).count();

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const r = {};
  const { page, errors } = await open(browser);
  r.nodes = await count(page, ".node");
  r.edges = await count(page, ".elabel");
  r.checks = await page.locator(".checks").innerText();
  await shot(page, "c01-overview");

  const sim = page.locator('.node[data-id="n_sim"]');
  await sim.click();
  r.onEdges = await count(page, ".elabel.on");
  await shot(page, "c02-select");
  await page.keyboard.press("r");
  await page.waitForTimeout(150);
  r.chainNodes = await count(page, ".node.on");
  await shot(page, "c03-chain");
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");

  await page.locator('.elabel[data-edge="e3"]').click();
  await page.waitForTimeout(150);
  await shot(page, "c04-edge");
  await page.locator('#selbar [data-act="answered"]').click();
  r.checksAfterAnswer = await page.locator(".checks").innerText();
  await page.keyboard.press("Escape");

  const split = await center(page.locator('.node[data-id="x_mss_split"]'));
  await page.locator('.node[data-id="x_mss_split"]').hover();
  const handle = await center(page.locator('.node[data-id="x_mss_split"] .handle.s'));
  await page.mouse.move(handle.x, handle.y);
  await page.mouse.down();
  await page.mouse.move(handle.x + 40, handle.y + 60, { steps: 4 });
  await page.mouse.move(handle.x + 60, handle.y + 150, { steps: 6 });
  await page.mouse.up();
  await page.waitForTimeout(150);
  await page.keyboard.type("按飞行任务划分，等于按飞行划分吗？");
  await page.keyboard.press("Enter");
  r.afterPullOut = { nodes: await count(page, ".node"), edges: await count(page, ".elabel") };
  await shot(page, "c05-pull-out");

  const box = await page.locator("#canvas").boundingBox();
  await page.mouse.dblclick(box.x + box.width - 180, box.y + box.height - 170);
  await page.keyboard.type("Real 子集的 7 种故障里，哪些和电机有关？");
  await page.keyboard.press("Enter");
  r.afterDbl = await count(page, ".node.note");
  r.lonelyShown = (await page.locator(".checks").innerText()).includes("没连线");

  const fresh = page.locator(".node.note").last();
  await fresh.hover();
  const h2 = await center(fresh.locator(".handle.w"));
  const target = await center(page.locator('.node[data-id="n_gap"]'));
  await page.mouse.move(h2.x, h2.y);
  await page.mouse.down();
  await page.mouse.move((h2.x + target.x) / 2, (h2.y + target.y) / 2, { steps: 5 });
  await page.mouse.move(target.x, target.y, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.press("4");
  r.newEdgeType = await page.locator("#selbar [aria-pressed='true']").first().innerText();
  await shot(page, "c06-connect");
  await page.keyboard.press("Escape");

  const before = { edges: await count(page, ".elabel"), type: await page.locator(".elabel").last().innerText() };
  await page.keyboard.press("Meta+z");
  const mid = await page.locator(".elabel").last().innerText();
  await page.keyboard.press("Meta+z");
  r.undo = { before, afterOne: mid, afterTwo: await count(page, ".elabel") };
  await page.keyboard.press("Meta+Shift+z");
  await page.keyboard.press("Meta+Shift+z");
  r.redo = { edges: await count(page, ".elabel"), type: await page.locator(".elabel").last().innerText() };

  await page.locator('.node[data-id="p_piw"]').dblclick();
  await page.waitForTimeout(350);
  const abs = page.locator("#abstract");
  const ab = await abs.boundingBox();
  await page.mouse.move(ab.x + 4, ab.y + 6);
  await page.mouse.down();
  await page.mouse.move(ab.x + ab.width - 10, ab.y + 44, { steps: 6 });
  await page.mouse.up();
  await page.waitForTimeout(100);
  await shot(page, "c07-peek-cut");
  const excerptsBefore = await count(page, ".node.excerpt");
  await page.locator('#cutbar [data-act="cut"]').click();
  r.cut = { before: excerptsBefore, after: await count(page, ".node.excerpt") };
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");

  await page.locator('[data-check="open"]').click();
  await page.waitForTimeout(200);
  r.checkMenu = await count(page, ".menu .mi");
  await shot(page, "c08-check-menu");
  await page.keyboard.press("Escape");

  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let i = 0; i < 5; i++) await page.mouse.wheel(0, 40, { modifiers: ["Meta"] }).catch(() => {});
  await page.keyboard.down("Meta"); await page.mouse.wheel(0, 120); await page.keyboard.up("Meta");
  await page.waitForTimeout(150);
  r.far = await page.locator("#world").evaluate((n) => n.classList.contains("far"));
  r.zoom = await page.locator("#zoom-pct").innerText();
  await shot(page, "c09-far");
  r.errors = errors;

  const dark = await open(browser, { theme: "dark", query: "?sel=c_base&chain=1" });
  await shot(dark.page, "c10-dark-chain");
  r.darkErrors = dark.errors;
  const phone = await open(browser, { width: 390, height: 760, query: "?shelf=0" });
  r.phoneOverflow = await phone.page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  await shot(phone.page, "c11-390");
  r.phoneErrors = phone.errors;
  await browser.close();
  console.log(JSON.stringify(r, null, 2));
}
main().catch((e) => { console.error(e); process.exit(1); });
