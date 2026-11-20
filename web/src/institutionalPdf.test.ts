import assert from "node:assert/strict";
import { test } from "node:test";
import { institutionalAction, institutionalHint, offersInstitutional } from "./institutionalPdf.ts";

test("未配置或已有 PDF 时不提供机构下载", () => {
  assert.equal(offersInstitutional(null), false);
  assert.equal(offersInstitutional({ status: "unavailable", detail: null }), false);
  assert.equal(offersInstitutional({ status: "ready", detail: null }), false);
  assert.equal(offersInstitutional({ status: "idle", detail: null }), true);
});

test("失败时显示服务端给出的原因并提供重试", () => {
  const failed = { status: "failed", detail: "机构下载未完成：请完成学校登录" } as const;
  assert.equal(institutionalHint(failed), "机构下载未完成：请完成学校登录");
  assert.equal(institutionalAction(failed.status), "重试学校订阅下载");
  assert.equal(institutionalAction("idle"), "用学校订阅下载（InstSci）");
});

test("下载中提示去 InstSci 窗口登录", () => {
  assert.match(institutionalHint({ status: "pending", detail: null }), /弹出的浏览器窗口/);
});
