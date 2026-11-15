import assert from "node:assert/strict";
import { test } from "node:test";
import { homeSurvey } from "./surveyHome.ts";
import type { SurveyRound, SurveyStatus } from "./topicView.ts";

const round = (over: Partial<SurveyRound> = {}): SurveyRound => ({
  number: 1, run_id: "r", iteration: 1, candidates: 100, new_papers: 80, passed: 30, new_passed: 28, undetermined: 0,
  failed_jobs: [], cost_usd: 0, coverage: 0.28, next_recommended: true, sources: [], uncovered: [], cancelled: false,
  started_at: "", finished_at: "", ...over,
});

const stages = (pending: number) => ["triage", "acquire", "parse", "extract", "assess", "score"].map((name, i) =>
  ({ name, done: i < 2 ? 10 : i === 2 ? 4 : 0, pending: i === 2 ? pending : 0, dead: 0 }));

const run = (over: Partial<SurveyStatus> = {}): SurveyStatus => ({ run_id: "r", status: "pending", rounds: [], last_error: null, ...over });

test("没调研过：开始调研；没有检索词时先提示起草", () => {
  assert.equal(homeSurvey(5, [], null).kind, "never");
  const none = homeSurvey(0, [], null);
  assert.ok(none.kind === "never" && /检索词/.test(none.text));
});

test("进行中：当前步骤和篇数进度，优先于已有记录", () => {
  const status = run({ progress: { iteration: 2, rounds: 2, candidates: 30, collected: true, stages: stages(6) } });
  const home = homeSurvey(5, [round()], status);
  assert.equal(home.kind, "running");
  if (home.kind !== "running") return;
  assert.equal(home.round, "第 2 / 2 轮");
  assert.deepEqual([home.done, home.total], [4, 10]);
  assert.match(home.text, /解析.*4 \/ 10 篇/);
});

test("进行中但还没有进度：显示准备中，不显示进度条", () => {
  const home = homeSurvey(5, [], run());
  assert.ok(home.kind === "running" && home.total === 0 && home.round === null);
});

test("已完成：相关论文累计和覆盖度建议", () => {
  const home = homeSurvey(5, [round(), round({ number: 2, new_passed: 38 })], run({ status: "done" }));
  assert.ok(home.kind === "done");
  if (home.kind !== "done") return;
  assert.equal(home.relevant, 66);
  assert.match(home.title, /再扩展一轮/);
});
