import assert from "node:assert/strict";
import { test } from "node:test";
import { en } from "./en.ts";
import { formatMessage, isValidBcp47, localizeError } from "./helpers.ts";
import { zhCN } from "./zh-CN.ts";

function flatten(obj: Record<string, unknown>, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out.set(path, value);
    } else if (value && typeof value === "object") {
      for (const [subKey, subVal] of flatten(value as Record<string, unknown>, path)) {
        out.set(subKey, subVal);
      }
    } else {
      assert.fail(`Unexpected non-string leaf at ${path}`);
    }
  }
  return out;
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{([a-zA-Z0-9_]+)\}/g)].map((m) => m[1]).sort();
}

test("zh-CN 与 en 消息表的全部键与占位符完全一致", () => {
  const zh = flatten(zhCN as unknown as Record<string, unknown>);
  const english = flatten(en as unknown as Record<string, unknown>);
  assert.deepEqual([...zh.keys()].sort(), [...english.keys()].sort());
  for (const [key, zhText] of zh) {
    const enText = english.get(key)!;
    assert.ok(zhText.trim().length > 0, `${key} zh-CN empty`);
    assert.ok(enText.trim().length > 0, `${key} en empty`);
    assert.deepEqual(placeholders(zhText), placeholders(enText), `placeholders differ at ${key}`);
  }
});

test("BCP 47 语言标签校验接受全球阅读语言并拒绝非法格式", () => {
  for (const valid of ["zh-CN", "en", "ja", "ko", "fr", "de", "es", "pt-BR", "sr-Cyrl-RS"]) {
    assert.equal(isValidBcp47(valid), true, valid);
  }
  for (const invalid of ["", "  ", "zh_CN", "x", "123", "en us", "ja/jp"]) {
    assert.equal(isValidBcp47(invalid), false, invalid);
  }
});

test("错误码按当前界面语言映射到说明文案", () => {
  assert.match(localizeError("subscription_background_task_unsupported", "zh-CN"), /ChatGPT/);
  assert.match(localizeError("subscription_background_task_unsupported", "en"), /user-initiated/i);
  assert.equal(formatMessage("Count {n}", { n: 5 }), "Count 5");
});
