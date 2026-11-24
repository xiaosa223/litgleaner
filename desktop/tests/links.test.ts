import assert from "node:assert/strict";
import { test } from "node:test";

import { classifyLink, launchUrlFrom, originOf } from "../src/links.ts";

const ORIGIN = "http://127.0.0.1:51234";

test("launchUrlFrom accepts only the service launch link on its own line", () => {
  const url = `${ORIGIN}/launch?token=abc_DEF-123`;
  assert.equal(launchUrlFrom(`${url}\n`), url);
  assert.equal(launchUrlFrom("领读器已启动，用这个链接打开（每次启动都会变）："), null);
  assert.equal(launchUrlFrom(`打开 ${url}`), null);
  assert.equal(launchUrlFrom("http://example.com:80/launch?token=abc"), null);
  assert.equal(launchUrlFrom("http://127.0.0.1:1/launch?token=a b"), null);
});

test("classifyLink keeps service pages in the window and sends web links out", () => {
  assert.equal(classifyLink(`${ORIGIN}/papers/1`, ORIGIN), "app");
  assert.equal(classifyLink("https://doi.org/10.1/x", ORIGIN), "external");
  assert.equal(classifyLink("http://127.0.0.1:9999/", ORIGIN), "external");
  assert.equal(classifyLink("mailto:a@example.com", ORIGIN), "external");
});

test("classifyLink blocks local files, custom schemes and garbage", () => {
  assert.equal(classifyLink("file:///etc/passwd", ORIGIN), "blocked");
  assert.equal(classifyLink("javascript:alert(1)", ORIGIN), "blocked");
  assert.equal(classifyLink("zotero://select", ORIGIN), "blocked");
  assert.equal(classifyLink("not a url", ORIGIN), "blocked");
  assert.equal(classifyLink(`${ORIGIN}/x`, ""), "external");
});

test("originOf strips path and query", () => {
  assert.equal(originOf(`${ORIGIN}/launch?token=t`), ORIGIN);
});
