import assert from "node:assert/strict";
import { test } from "node:test";
import { searchingSteps, surveySteps, type SurveyProgress } from "./surveySteps.ts";

const NAMES = ["triage", "acquire", "parse", "extract", "assess", "score"];
const progress = (counts: [number, number, number][], collected = true): SurveyProgress => ({
  iteration: 1, rounds: 2, candidates: 100, collected,
  stages: NAMES.map((name, i) => ({ name, done: counts[i]?.[0] ?? 0, pending: counts[i]?.[1] ?? 0, dead: counts[i]?.[2] ?? 0 })),
});
const states = (p: SurveyProgress) => surveySteps(p).map((s) => s.state);

test("候选还没收录时停在检索来源", () => {
  assert.deepEqual(states(progress([], false)), ["active", "todo", "todo", "todo", "todo", "todo", "todo", "todo"]);
});

test("有排队任务的阶段是当前阶段，之前的都算完成", () => {
  const steps = surveySteps(progress([[100, 0, 0], [28, 0, 0], [12, 5, 0]]));
  assert.deepEqual(steps.map((s) => s.state), ["done", "done", "done", "active", "todo", "todo", "todo", "todo"]);
  assert.deepEqual([steps[3].done, steps[3].total], [12, 17]);
});

test("阶段之间没有排队任务时，下一个阶段算当前", () => {
  assert.deepEqual(states(progress([[100, 0, 0], [28, 0, 0]])), ["done", "done", "done", "active", "todo", "todo", "todo", "todo"]);
});

test("刚收录、还没排任务时从初筛开始", () => {
  assert.deepEqual(states(progress([])), ["done", "active", "todo", "todo", "todo", "todo", "todo", "todo"]);
});

test("六个阶段都结束后进入汇总，失败数保留", () => {
  const steps = surveySteps(progress([[100, 0, 0], [20, 0, 2], [20, 0, 0], [20, 0, 0], [20, 0, 0], [20, 0, 0]]));
  assert.equal(steps[7].state, "active");
  assert.equal(steps[2].dead, 2);
});

test("预览检索中只有检索来源在进行；检索完成后显示候选数", () => {
  assert.deepEqual(searchingSteps(null).map((s) => s.state), ["active", "todo", "todo", "todo", "todo", "todo", "todo", "todo"]);
  const found = searchingSteps(37);
  assert.deepEqual([found[0].state, found[0].total, found[1].state], ["done", 37, "todo"]);
});
