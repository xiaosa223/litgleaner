import assert from "node:assert/strict";
import { test } from "node:test";
import { resolveTheme } from "./theme.ts";

test("跟随系统时按系统深浅色解析", () => {
  assert.equal(resolveTheme("system", true), "dark");
  assert.equal(resolveTheme("system", false), "light");
});

test("明确选了浅色或深色时不看系统设置", () => {
  assert.equal(resolveTheme("light", true), "light");
  assert.equal(resolveTheme("dark", false), "dark");
});
