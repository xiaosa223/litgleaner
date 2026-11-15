import assert from "node:assert/strict";
import { test } from "node:test";
import { loadErrorMessage, OFFLINE } from "./loadError.ts";

test("连不上服务时不显示浏览器的英文报错", () => {
  assert.equal(loadErrorMessage(new TypeError("Failed to fetch")), OFFLINE);
});

test("服务返回的错误原样显示，没有信息时给通用提示", () => {
  assert.equal(loadErrorMessage(new Error("课题不存在")), "课题不存在");
  assert.equal(loadErrorMessage("x"), "加载失败，请重试。");
});
