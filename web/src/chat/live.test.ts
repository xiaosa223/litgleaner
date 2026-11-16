import assert from "node:assert/strict";
import { test } from "node:test";
import { applyLive, idleLive, parseLive, phaseText, type LiveEvent } from "./live.ts";

const run = (events: LiveEvent[]) => events.reduce(applyLive, idleLive);

test("阶段依次推进，草稿只保留最新一份", () => {
  const state = run([
    { type: "phase", phase: "retrieving" }, { type: "phase", phase: "generating" },
    { type: "draft", statements: ["第一句"] }, { type: "draft", statements: ["第一句", "第二句"] },
  ]);
  assert.equal(state.phase, "generating");
  assert.deepEqual(state.draft, ["第一句", "第二句"]);
  assert.equal(state.ended, null);
});

test("核验后草稿整段丢弃，不残留被删掉的说法", () => {
  const state = run([{ type: "draft", statements: ["会被删掉的说法"] }, { type: "phase", phase: "verifying" }, { type: "final" }]);
  assert.deepEqual(state.draft, []);
  assert.equal(state.ended, "final");
});

test("不在本进程执行时退回轮询", () => {
  assert.equal(run([{ type: "not_live" }]).ended, "not_live");
});

test("出错时保留可读原因，草稿丢弃", () => {
  const state = run([{ type: "draft", statements: ["半句"] }, { type: "error", message: "模型超时" }]);
  assert.equal(state.ended, "error");
  assert.equal(state.error, "模型超时");
  assert.deepEqual(state.draft, []);
});

test("阶段文字带上回答者", () => {
  assert.equal(phaseText("sending", "Claude Code"), "已发给 Claude Code，等待回答…");
  assert.equal(phaseText("retrieving", null), "正在从论文和你的笔记里找相关内容…");
});

test("解析服务端事件：草稿按空行切成陈述，未知事件忽略", () => {
  assert.deepEqual(parseLive("draft", '{"text":"第一句\\n\\n第二句"}'), { type: "draft", statements: ["第一句", "第二句"] });
  assert.deepEqual(parseLive("draft", '{"text":""}'), { type: "draft", statements: [] });
  assert.deepEqual(parseLive("phase", '{"phase":"sending"}'), { type: "phase", phase: "sending" });
  assert.deepEqual(parseLive("final", '{"question_id":"q1"}'), { type: "final" });
  assert.deepEqual(parseLive("error", '{"message":"超时"}'), { type: "error", message: "超时" });
  assert.deepEqual(parseLive("not_live", '{"message":"x"}'), { type: "not_live" });
  assert.equal(parseLive("phase", '{"phase":"bogus"}'), null);
  assert.equal(parseLive("other", "{}"), null);
});

test("连接断开时浏览器自带的 error 事件没有数据，不当作服务端事件", () => {
  assert.equal(parseLive("error", undefined), null);
  assert.equal(parseLive("draft", "not json"), null);
});
