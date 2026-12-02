import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { en } from "./en.ts";
import { zhCN } from "./zh-CN.ts";

const webSrcRoot = fileURLToPath(new URL("..", import.meta.url));
const CJK_RE = /[\u4e00-\u9fff]/;

// 仅豁免精确的非界面算法或后端协议匹配字面量，禁止按文件整批豁免。
const PRODUCTION_LITERAL_WHITELIST: Readonly<Record<string, readonly string[]>> = {
  "text.tsx": [
    "/^(references|bibliography|参\\s*考\\s*文\\s*献)$/i",
  ],
  "surveyReceipts.ts": [
    "/^最终候选达到 \\w+=(\\d+)/",
    "/^种子 DOI 达到 \\w+=(\\d+)/",
    "/^部分种子 DOI 无效/",
    "/^未配置非空关键词/",
    "/^配置变化，本轮停止/",
    "/^(\\w+) 没有启用支持该能力的来源$/",
    "/^([\\w.-]+)\\/(\\w+) 查询失败：(.+)$/",
    "/^([\\w.-]+)\\/(\\w+) 达到来源或调研上限/",
  ],
  "topicView.ts": [
    "/^(\\w+) 没有启用支持该能力的来源$/",
    "\"没有启用支持该能力的来源\"",
    "\"关键词\"",
  ],
};

// 英文词表中仅允许极少数显式审计的中文自称或 Zotero 标签协议字面量。
const EN_DICTIONARY_WHITELIST: Readonly<Record<string, readonly string[]>> = {
  "common.brandSub": ["拾穗"],
  "today.languageToggleZh": ["中文"],
  "settings.uiLanguageZh": ["简体中文"],
  "settings.zoteroDesc": ["已读"],
};

function walkSources(directory: string, predicate: (relPath: string) => boolean): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) {
      out.push(...walkSources(full, predicate));
      continue;
    }
    const rel = relative(webSrcRoot, full).replace(/\\/g, "/");
    if (predicate(rel)) out.push(full);
  }
  return out.sort();
}

function isProductionSource(relPath: string): boolean {
  if (!/\.(?:ts|tsx)$/.test(relPath)) return false;
  if (/\.test\.(?:ts|tsx)$/.test(relPath)) return false;
  if (relPath.startsWith("i18n/")) return false;
  return true;
}

function stripCommentsPreservingLines(source: string): string {
  const out: string[] = [];
  let i = 0;
  let state: "code" | "line" | "block" | "single" | "double" | "template" | "regex" = "code";
  const templateBraceDepths: number[] = [];
  let braceDepth = 0;
  let inRegexClass = false;

  const prevNonSpaceChar = (): string => {
    for (let j = out.length - 1; j >= 0; j -= 1) {
      const ch = out[j];
      if (!/\s/.test(ch)) return ch;
    }
    return "";
  };

  const canStartRegex = (): boolean => {
    const prev = prevNonSpaceChar();
    if (!prev) return true;
    return "(=,[!&|?:;{}~^+-*%<>".includes(prev);
  };

  while (i < source.length) {
    const ch = source[i];
    const next = source[i + 1] ?? "";

    if (state === "line") {
      if (ch === "\n") {
        out.push("\n");
        state = "code";
      } else {
        out.push(" ");
      }
      i += 1;
      continue;
    }

    if (state === "block") {
      if (ch === "*" && next === "/") {
        out.push("  ");
        i += 2;
        state = "code";
      } else {
        out.push(ch === "\n" ? "\n" : " ");
        i += 1;
      }
      continue;
    }

    if (state === "single") {
      out.push(ch);
      if (ch === "\\" && i + 1 < source.length) {
        out.push(next);
        i += 2;
      } else {
        if (ch === "'") state = "code";
        i += 1;
      }
      continue;
    }

    if (state === "double") {
      out.push(ch);
      if (ch === "\\" && i + 1 < source.length) {
        out.push(next);
        i += 2;
      } else {
        if (ch === "\"") state = "code";
        i += 1;
      }
      continue;
    }

    if (state === "regex") {
      out.push(ch);
      if (ch === "\\" && i + 1 < source.length) {
        out.push(next);
        i += 2;
      } else if (ch === "[" && !inRegexClass) {
        inRegexClass = true;
        i += 1;
      } else if (ch === "]" && inRegexClass) {
        inRegexClass = false;
        i += 1;
      } else if ((ch === "/" && !inRegexClass) || ch === "\n") {
        inRegexClass = false;
        state = "code";
        i += 1;
      } else {
        i += 1;
      }
      continue;
    }

    if (state === "template") {
      if (ch === "\\" && i + 1 < source.length) {
        out.push(ch, next);
        i += 2;
      } else if (ch === "$" && next === "{") {
        out.push("${");
        braceDepth += 1;
        templateBraceDepths.push(braceDepth);
        state = "code";
        i += 2;
      } else {
        out.push(ch);
        if (ch === "`") state = "code";
        i += 1;
      }
      continue;
    }

    // state === "code"
    if (ch === "/" && next === "/" && source[i - 1] !== ":") {
      out.push("  ");
      i += 2;
      state = "line";
      continue;
    }
    if (ch === "/" && next === "*") {
      out.push("  ");
      i += 2;
      state = "block";
      continue;
    }
    if (ch === "'") {
      out.push(ch);
      i += 1;
      state = "single";
      continue;
    }
    if (ch === "\"") {
      out.push(ch);
      i += 1;
      state = "double";
      continue;
    }
    if (ch === "`") {
      out.push(ch);
      i += 1;
      state = "template";
      continue;
    }
    if (ch === "/" && canStartRegex()) {
      out.push(ch);
      i += 1;
      inRegexClass = false;
      state = "regex";
      continue;
    }
    if (ch === "{") {
      braceDepth += 1;
      out.push(ch);
      i += 1;
      continue;
    }
    if (ch === "}") {
      out.push(ch);
      if (templateBraceDepths.length > 0 && templateBraceDepths[templateBraceDepths.length - 1] === braceDepth) {
        templateBraceDepths.pop();
        braceDepth -= 1;
        state = "template";
      } else {
        braceDepth = Math.max(0, braceDepth - 1);
      }
      i += 1;
      continue;
    }

    out.push(ch);
    i += 1;
  }

  return out.join("");
}

function flattenDictionary(obj: Record<string, unknown>, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out.set(path, value);
    } else if (value && typeof value === "object") {
      for (const [subKey, subVal] of flattenDictionary(value as Record<string, unknown>, path)) {
        out.set(subKey, subVal);
      }
    } else {
      assert.fail(`Unexpected non-string entry in i18n dictionary at ${path}`);
    }
  }
  return out;
}

function extractPlaceholders(text: string): string[] {
  return [...text.matchAll(/\{([a-zA-Z0-9_]+)\}/g)].map((m) => m[1]).sort();
}

test("生产代码不含未国际化的硬编码中文（ADR 0032 防漏译门禁）", () => {
  const files = walkSources(webSrcRoot, isProductionSource);
  const staleWhitelist: string[] = [];
  const violations: string[] = [];

  for (const fullPath of files) {
    const relPath = relative(webSrcRoot, fullPath).replace(/\\/g, "/");
    let stripped = stripCommentsPreservingLines(readFileSync(fullPath, "utf8"));
    const allowList = PRODUCTION_LITERAL_WHITELIST[relPath] ?? [];
    for (const allowedLiteral of allowList) {
      if (!stripped.includes(allowedLiteral)) {
        staleWhitelist.push(`${relPath}: stale whitelist literal ${allowedLiteral}`);
      } else {
        stripped = stripped.split(allowedLiteral).join(" ".repeat(allowedLiteral.length));
      }
    }

    const lines = stripped.split("\n");
    lines.forEach((line, index) => {
      if (CJK_RE.test(line)) {
        violations.push(`${relPath}:${index + 1}: ${line.trim()}`);
      }
    });
  }

  assert.deepEqual(staleWhitelist, [], `发现已失效的白名单项，请清理 web/src/i18n/i18n.lint.test.ts：\n${staleWhitelist.join("\n")}`);
  assert.equal(
    violations.length,
    0,
    `发现 ${violations.length} 处硬编码中文，请迁移到 web/src/i18n/：\n${violations.slice(0, 60).join("\n")}${violations.length > 60 ? `\n... 另有 ${violations.length - 60} 处` : ""}`,
  );
});

test("React 组件不静态读取 MESSAGES[\"zh-CN\"]（必须通过 useI18n() 或动态语言读取）", () => {
  const tsxFiles = walkSources(webSrcRoot, (rel) => isProductionSource(rel) && rel.endsWith(".tsx"));
  const offenders: string[] = [];
  for (const fullPath of tsxFiles) {
    const relPath = relative(webSrcRoot, fullPath).replace(/\\/g, "/");
    const stripped = stripCommentsPreservingLines(readFileSync(fullPath, "utf8"));
    stripped.split("\n").forEach((line, index) => {
      if (/MESSAGES\s*\[\s*["']zh-CN["']\s*\]/.test(line)) {
        offenders.push(`${relPath}:${index + 1}: ${line.trim()}`);
      }
    });
  }
  assert.deepEqual(
    offenders,
    [],
    `组件不得写死 MESSAGES["zh-CN"]，请改用 useI18n() 或 MESSAGES[getUILanguage()]：\n${offenders.join("\n")}`,
  );
});

test("zh-CN 与 en 词表键集合 100% 一致、无空值且占位符完全匹配", () => {
  const zhMap = flattenDictionary(zhCN as unknown as Record<string, unknown>);
  const enMap = flattenDictionary(en as unknown as Record<string, unknown>);

  const missingInEn = [...zhMap.keys()].filter((k) => !enMap.has(k));
  const extraInEn = [...enMap.keys()].filter((k) => !zhMap.has(k));
  assert.deepEqual(missingInEn, [], `en.ts 缺少键（需同步 web/src/i18n/）：${missingInEn.join(", ")}`);
  assert.deepEqual(extraInEn, [], `en.ts 多出多余键（需同步 web/src/i18n/）：${extraInEn.join(", ")}`);

  const problems: string[] = [];
  for (const [key, zhText] of zhMap) {
    const enText = enMap.get(key)!;
    if (!zhText.trim()) problems.push(`zh-CN key "${key}" is empty`);
    if (!enText.trim()) problems.push(`en key "${key}" is empty`);
    const zhPh = extractPlaceholders(zhText);
    const enPh = extractPlaceholders(enText);
    if (JSON.stringify(zhPh) !== JSON.stringify(enPh)) {
      problems.push(`placeholder mismatch at "${key}": zh-CN=[${zhPh.join(", ")}] vs en=[${enPh.join(", ")}]`);
    }
  }
  assert.deepEqual(problems, [], `词表内容或占位符不一致：\n${problems.join("\n")}`);
});

test("en 词表除显式白名单外不得残留中文字符", () => {
  const enMap = flattenDictionary(en as unknown as Record<string, unknown>);
  const staleWhitelist: string[] = [];
  const offenders: string[] = [];

  for (const [key, allowTokens] of Object.entries(EN_DICTIONARY_WHITELIST)) {
    const value = enMap.get(key);
    if (value === undefined) {
      staleWhitelist.push(`missing en key "${key}"`);
      continue;
    }
    for (const token of allowTokens) {
      if (!value.includes(token)) {
        staleWhitelist.push(`en key "${key}" no longer contains whitelisted token "${token}"`);
      }
    }
  }

  for (const [key, rawText] of enMap) {
    let text = rawText;
    for (const token of EN_DICTIONARY_WHITELIST[key] ?? []) {
      text = text.split(token).join("");
    }
    if (CJK_RE.test(text)) {
      offenders.push(`web/src/i18n/en: key "${key}" contains Chinese characters: ${JSON.stringify(rawText)}`);
    }
  }

  assert.deepEqual(staleWhitelist, [], `en 白名单包含失效条目：\n${staleWhitelist.join("\n")}`);
  assert.deepEqual(offenders, [], `en 词表残留中文字符，请翻译：\n${offenders.join("\n")}`);
});
