import assert from "node:assert/strict";
import { test } from "node:test";
import { backTarget, parseRoute, paths, withQuery } from "./routes.ts";

test("首页和未知地址都落到今天", () => {
  assert.deepEqual(parseRoute("/"), { name: "today" });
  assert.deepEqual(parseRoute("/nope/x"), { name: "today" });
});

test("各页面地址", () => {
  assert.deepEqual(parseRoute("/topics"), { name: "topics" });
  assert.deepEqual(parseRoute("/topics/"), { name: "topics" });
  assert.deepEqual(parseRoute("/library"), { name: "library" });
  assert.deepEqual(parseRoute("/knowledge"), { name: "knowledge" });
  assert.deepEqual(parseRoute("/knowledge/review"), { name: "review" });
  assert.equal(paths.review, "/knowledge/review");
  assert.deepEqual(parseRoute("/knowledge/other"), { name: "today" });
  assert.deepEqual(parseRoute("/chat"), { name: "today" });
  assert.deepEqual(parseRoute("/settings"), { name: "settings" });
});

test("带编号的地址解码编号，生成的地址能解析回来", () => {
  assert.deepEqual(parseRoute("/papers/01ABC"), { name: "paper", paperId: "01ABC" });
  assert.deepEqual(parseRoute(paths.paper("a/b c")), { name: "paper", paperId: "a/b c" });
  assert.deepEqual(parseRoute(paths.canvas("01CV")), { name: "canvas", canvasId: "01CV" });
  assert.deepEqual(parseRoute(paths.topic("eeg 基础")), { name: "topic", topicId: "eeg 基础" });
});

test("编号里有坏的转义时不抛错，回到今天", () => {
  assert.deepEqual(parseRoute("/papers/%E0%A4%A"), { name: "today" });
});

test("没有应用内历史时，返回落到同源的来源页", () => {
  const origin = "http://127.0.0.1:8765";
  assert.equal(backTarget(origin + "/topics/t1#export", origin, "/papers/p1", "/"), "/topics/t1#export");
  assert.equal(backTarget(origin + "/library?status=reading", origin, "/papers/p1", "/"), "/library?status=reading");
});

test("来源页是别的站点、为空或就是当前页时，返回默认页", () => {
  const origin = "http://127.0.0.1:8765";
  assert.equal(backTarget("https://example.org/x", origin, "/papers/p1", "/"), "/");
  assert.equal(backTarget("", origin, "/papers/p1", "/"), "/");
  assert.equal(backTarget(origin + "/papers/p1", origin, "/papers/p1", "/"), "/");
  assert.equal(backTarget("not a url", origin, "/papers/p1", "/library"), "/library");
});

test("改地址参数：空值删除，其余保留，hash 不丢", () => {
  const next = withQuery("http://h/library?status=read&q=x#a", { status: "reading", q: null });
  assert.equal(next, "/library?status=reading#a");
});
