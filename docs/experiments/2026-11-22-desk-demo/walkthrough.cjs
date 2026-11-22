const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const base = process.argv[2] || "http://127.0.0.1:8790/desk-demo/index.html";
const out = process.argv[3] || ".";
const shot = (page, name) => page.screenshot({ path: path.join(out, name + ".png") });

async function open(browser, { width = 1280, height = 720, theme = "light", query = "" } = {}) {
  const page = await browser.newPage({ viewport: { width, height }, colorScheme: theme });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto(base + query);
  await page.waitForTimeout(400);
  return { page, errors };
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const report = {};
  const { page, errors } = await open(browser);
  report.topWraps = await page.evaluate(() => document.querySelector(".top").scrollWidth > document.querySelector(".top").clientWidth);
  report.rows = await page.locator("tr.prow").count();
  await shot(page, "01-matrix");
  await page.locator('[data-claim-card="c1"]').hover();
  await page.waitForTimeout(250);
  report.claimHits = await page.locator("td.ev").count();
  await shot(page, "02-claim-hover");
  await page.mouse.move(900, 700);
  await page.locator('.evchip[data-ev-axis2="real"]').first().click();
  await page.waitForTimeout(450);
  await shot(page, "03-peek");
  await page.keyboard.press("Escape");
  await page.locator('[data-act="pilot-go"]').click();
  await page.waitForTimeout(300);
  await page.locator(".scroll").evaluate((n) => { n.scrollLeft = 900; n.scrollTop = 120; });
  await shot(page, "04-pilot-filling");
  await page.waitForTimeout(1600);
  await shot(page, "05-pilot-done");
  await page.locator(".scroll").evaluate((n) => { n.scrollLeft = 0; });
  const first = page.locator(".cell").first();
  await first.focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press(" ");
  await page.waitForTimeout(400);
  report.keyboardPeek = await page.locator(".peek.open .l").textContent();
  await shot(page, "06-keyboard-peek");
  await page.keyboard.press("Escape");
  await page.keyboard.press("2");
  await page.waitForTimeout(250);
  await page.dragAndDrop('.pcard[data-drag]:has-text("电机阈值保护")', '.lane[data-lane="tf"]');
  await page.waitForTimeout(250);
  await page.keyboard.press("1");
  await page.locator('.cell[data-axis="method"]').first().focus();
  await page.keyboard.press("m");
  await page.locator('[data-pile-pick="deep"]').click();
  await page.waitForTimeout(200);
  report.keyboardMove = await page.evaluate(() => {
    const rows = [...document.querySelectorAll("tr.pile, tr.prow")];
    const pileAt = rows.findIndex((r) => r.dataset.pileRow === "deep");
    const next = rows.findIndex((r, i) => i > pileAt && r.dataset.pileRow);
    const imu = rows.findIndex((r) => r.querySelector(".plabel")?.textContent === "IMU-FE");
    return imu > pileAt && (next < 0 || imu < next);
  });
  await page.keyboard.press("2");
  report.dragMoved = await page.locator('.lane[data-lane="tf"] .pcard', { hasText: "电机阈值保护" }).count();
  await shot(page, "07-piles");
  await page.keyboard.press("1");
  for (const label of ["IMU-FE", "多尺度集成", "PIWich"]) {
    await page.locator('tr.prow', { hasText: label }).first().hover();
    await page.locator('tr.prow', { hasText: label }).first().locator(".sel").check();
  }
  await page.keyboard.press("3");
  await page.waitForTimeout(250);
  await shot(page, "08-compare");
  await page.keyboard.press("1");
  await page.keyboard.press("d");
  await page.waitForTimeout(250);
  await shot(page, "09-decision");
  await page.locator('[data-act="decide-save"]').click();
  await page.waitForTimeout(250);
  await shot(page, "10-suggest");
  await page.keyboard.press("Escape");
  await page.keyboard.press("a");
  await page.waitForTimeout(250);
  await shot(page, "11-add-axis");
  await page.keyboard.press("Escape");
  await page.keyboard.press("Meta+k");
  await page.keyboard.type("PIW");
  await page.waitForTimeout(200);
  await shot(page, "12-palette");
  report.errors = errors;

  const dark = await open(browser, { theme: "dark", query: "?peek=" + encodeURIComponent("IMU-FE|results") });
  await dark.page.waitForTimeout(400);
  await shot(dark.page, "13-dark-peek");
  report.darkErrors = dark.errors;

  const mid = await open(browser, { width: 900, height: 720 });
  await shot(mid.page, "14-900");
  const phone = await open(browser, { width: 390, height: 760 });
  report.phoneOverflow = await phone.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  await shot(phone.page, "15-390");
  await phone.page.locator(".mcard .ax").first().click();
  await phone.page.waitForTimeout(400);
  await shot(phone.page, "16-390-peek");
  report.phoneErrors = phone.errors;
  await browser.close();
  console.log(JSON.stringify(report, null, 2));
}

main().catch((e) => { console.error(e); process.exit(1); });
