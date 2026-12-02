import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import {
  DESKTOP_MESSAGES,
  desktopMessages,
  formatDesktopMessage,
  normalizeDesktopLocale,
  parseUiLanguageFromYaml,
  resolveDesktopLocale,
} from "../src/i18n.ts";

const SRC_ROOT = join(import.meta.dirname, "..", "src");
const ASSETS_ROOT = join(import.meta.dirname, "..", "assets");
const CJK_RE = /[\u4e00-\u9fff]/;

function stripCommentsPreservingLines(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, " "))
    .replace(/(^|[^:\\])\/\/[^\n]*/g, "$1");
}

function placeholders(template: string): string[] {
  return [...template.matchAll(/\{([a-zA-Z0-9_]+)\}/g)].map((m) => m[1]).sort();
}

test("desktop/src 非 i18n.ts 源码不得残留未国际化的中文文案", () => {
  const violations: string[] = [];
  for (const name of readdirSync(SRC_ROOT).sort()) {
    if (!name.endsWith(".ts") || name === "i18n.ts") continue;
    const clean = stripCommentsPreservingLines(readFileSync(join(SRC_ROOT, name), "utf-8"));
    clean.split("\n").forEach((line, index) => {
      if (CJK_RE.test(line)) {
        violations.push(`desktop/src/${name}:${index + 1}: ${line.trim()}`);
      }
    });
  }
  assert.equal(
    violations.length,
    0,
    `desktop/src 中存在 ${violations.length} 处硬编码中文，请迁移到 desktop/src/i18n.ts：\n${violations.join("\n")}`,
  );
});

test("desktop 词表 zh-CN 与 en 键集合、非空与占位符完全一致，且 en 不含中文", () => {
  const zhKeys = Object.keys(DESKTOP_MESSAGES["zh-CN"]).sort();
  const enKeys = Object.keys(DESKTOP_MESSAGES.en).sort();
  assert.deepEqual(zhKeys, enKeys);

  for (const key of zhKeys as Array<keyof typeof DESKTOP_MESSAGES["zh-CN"]>) {
    const zhText = DESKTOP_MESSAGES["zh-CN"][key];
    const enText = DESKTOP_MESSAGES.en[key];
    assert.ok(zhText.trim().length > 0, `zh-CN.${key} is empty`);
    assert.ok(enText.trim().length > 0, `en.${key} is empty`);
    assert.deepEqual(placeholders(zhText), placeholders(enText), `placeholders mismatch at ${key}`);
    assert.equal(CJK_RE.test(enText), false, `en.${key} must not contain Chinese: ${enText}`);
  }
});

test("desktop locale 归一化与 app.local.yaml 偏好解析", () => {
  assert.equal(normalizeDesktopLocale("zh-CN"), "zh-CN");
  assert.equal(normalizeDesktopLocale("zh_TW"), "zh-CN");
  assert.equal(normalizeDesktopLocale("en-US"), "en");
  assert.equal(normalizeDesktopLocale("ja-JP"), "en");
  assert.equal(normalizeDesktopLocale(""), "en");

  assert.equal(parseUiLanguageFromYaml("language:\n  ui: en\n  reading: en\n"), "en");
  assert.equal(parseUiLanguageFromYaml("language:\n  ui: \"zh-CN\" # comment\n"), "zh-CN");
  assert.equal(parseUiLanguageFromYaml("language: { ui: en, reading: ja }\n"), "en");
  assert.equal(parseUiLanguageFromYaml("other:\n  ui: en\n"), null);

  const dir = mkdtempSync(join(tmpdir(), "litgleaner-desk-i18n-"));
  try {
    assert.equal(resolveDesktopLocale(dir, "en-US"), "en");
    assert.equal(resolveDesktopLocale(dir, "zh-CN"), "zh-CN");
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "app.local.yaml"), "language:\n  ui: en\n  reading: zh-CN\n", "utf-8");
    assert.equal(resolveDesktopLocale(dir, "zh-CN"), "en");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("desktop formatDesktopMessage 与 loading-en.html 存在且无中文", () => {
  const zh = desktopMessages("zh-CN");
  const en = desktopMessages("en");
  assert.equal(zh.trayOpenReader, "打开领读器");
  assert.equal(en.trayOpenReader, "Open LitGleaner");
  assert.equal(zh.menuFile, "文件");
  assert.equal(en.menuFile, "File");
  assert.equal(
    formatDesktopMessage(zh.startFailureMessage, { reason: "timeout" }),
    "拾穗没能启动：timeout",
  );
  assert.equal(
    formatDesktopMessage(en.startFailureMessage, { reason: "timeout" }),
    "LitGleaner could not start: timeout",
  );
  assert.equal(
    formatDesktopMessage(zh.startFailureDetail, { tail: "err", logFile: "a.log" }),
    "err\n\n完整日志：a.log",
  );
  assert.equal(
    formatDesktopMessage(en.startFailureDetail, { tail: "err", logFile: "a.log" }),
    "err\n\nFull log: a.log",
  );
  assert.equal(
    formatDesktopMessage(zh.pythonSpawnFailed, { reason: "ENOENT" }),
    "无法启动内置 Python：ENOENT",
  );
  assert.equal(
    formatDesktopMessage(en.pythonSpawnFailed, { reason: "ENOENT" }),
    "Failed to launch bundled Python: ENOENT",
  );
  assert.equal(
    formatDesktopMessage(en.unexpectedExitMessage, { code: 1 }),
    "LitGleaner background service exited unexpectedly (code 1)",
  );
  const enLoading = readFileSync(join(ASSETS_ROOT, "loading-en.html"), "utf-8");
  assert.equal(CJK_RE.test(enLoading), false, "desktop/assets/loading-en.html must not contain Chinese");
  assert.match(enLoading, /lang="en"/);
});
