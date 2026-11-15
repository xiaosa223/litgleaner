import assert from "node:assert/strict";
import { test } from "node:test";
import { cardSlot, gateX, pile, pileBeneath, pileX, previewedScene, papersInProgress, stageScene, PILES } from "./surveyScene.ts";
import type { SurveyProgress } from "./surveySteps.ts";

const NAMES = ["triage", "acquire", "parse", "extract", "assess", "score"];
const WORKERS = [4, 4, 4, 4, 4, 1];
const progress = (counts: [number, number, number][], extra: Partial<SurveyProgress> = {}): SurveyProgress => ({
  iteration: 1, rounds: 2, candidates: 100, collected: true,
  stages: NAMES.map((name, i) => ({ name, done: counts[i]?.[0] ?? 0, pending: counts[i]?.[1] ?? 0, dead: counts[i]?.[2] ?? 0, workers: WORKERS[i] })),
  ...extra,
});
const sum = (list: number[]) => list.reduce((a, b) => a + b, 0);

test("候选还没收录时只有来源一摞，并且还在流入", () => {
  const scene = stageScene(progress([], { collected: false }));
  assert.equal(scene.cards[pile.source], 100);
  assert.equal(sum(scene.cards), 100);
  assert.equal(scene.inflow, true);
  assert.equal(scene.activeGate, null);
});

test("初筛进行中：排队的一摞让出正在处理的几张，完成的在闸门右边", () => {
  const scene = stageScene(progress([[60, 40, 0]]));
  assert.equal(scene.lanes, 4);
  assert.equal(scene.activeGate, 0);
  assert.equal(scene.modelAtWork, true);
  assert.equal(scene.cards[pile.gate(0)], 4);
  assert.equal(scene.cards[pile.queue(0)], 36);
  assert.equal(scene.cards[pile.done(0)], 60);
  assert.equal(scene.cards[pile.source], 0);
  assert.equal(scene.leftBehind[pile.done(0)], false);
});

test("下一阶段排队后，没进入下一阶段的留在原地并标为留下", () => {
  const scene = stageScene(progress([[100, 0, 0], [5, 23, 2]]));
  assert.equal(scene.cards[pile.done(0)], 70);
  assert.equal(scene.leftBehind[pile.done(0)], true);
  assert.equal(scene.cards[pile.queue(1)] + scene.cards[pile.gate(1)], 23);
  assert.equal(scene.cards[pile.done(1)], 5);
  assert.equal(scene.cards[pile.dead(1)], 2);
  assert.equal(scene.modelAtWork, false);
  assert.equal(scene.passedGates, 1);
});

test("中间阶段没有任务时，留下的数量按后面第一个有任务的阶段算", () => {
  const scene = stageScene(progress([[100, 0, 0], [0, 0, 0], [0, 28, 0]]));
  assert.equal(scene.cards[pile.done(0)], 72);
  assert.equal(scene.leftBehind[pile.done(0)], true);
});

test("不并发的阶段只有一张卡片在处理", () => {
  const all: [number, number, number] = [28, 0, 0];
  const scene = stageScene(progress([[100, 0, 0], all, all, all, all, [3, 25, 0]]));
  assert.equal(scene.activeGate, 5);
  assert.equal(scene.cards[pile.gate(5)], 1);
  assert.equal(papersInProgress(progress([[100, 0, 0], all, all, all, all, [3, 25, 0]])), 1);
});

test("篇数太多时一张卡片代表多篇，每摞至少一张", () => {
  const scene = stageScene(progress([[990, 9, 1]], { candidates: 1000 }));
  assert.equal(scene.papersPerCard, 10);
  assert.equal(scene.cards[pile.done(0)], 99);
  assert.equal(scene.cards[pile.dead(0)], 1);
  assert.equal(scene.cards[pile.queue(0)] + scene.cards[pile.gate(0)], 1);
});

test("旧后端没有并发数时按一条车道显示", () => {
  const old = progress([[10, 90, 0]]);
  const scene = stageScene({ ...old, stages: old.stages.map(({ workers: _, ...rest }) => rest) });
  assert.equal(scene.lanes, 1);
  assert.equal(scene.cards[pile.gate(0)], 1);
});

test("预览完成后只有来源一摞", () => {
  const scene = previewedScene(37);
  assert.equal(scene.cards[pile.source], 37);
  assert.equal(sum(scene.cards), 37);
  assert.equal(scene.cards.length, PILES);
  assert.equal(scene.inflow, false);
});

test("每两个闸门之间只有一个落脚点：上一阶段完成的在下面，下一阶段排队的叠在上面", () => {
  assert.ok(pileX(pile.queue(2)) < gateX(2) && gateX(2) < pileX(pile.done(2)));
  assert.equal(pileX(pile.done(2)), pileX(pile.queue(3)));
  assert.equal(pileX(pile.source), pileX(pile.queue(0)));
  assert.equal(pileBeneath(pile.queue(3)), pile.done(2));
  assert.equal(pileBeneath(pile.queue(0)), pile.source);
  assert.equal(pileBeneath(pile.done(2)), null);
  assert.equal(pileBeneath(pile.gate(2)), null);
  assert.ok(pileX(pile.done(5)) > gateX(5));
});

test("一摞按车道轮流摆，摆满一层再叠高；处理中的卡片每条车道一张", () => {
  const first = cardSlot(pile.queue(0), 0, 4);
  const fifth = cardSlot(pile.queue(0), 4, 4);
  assert.equal(first.z, fifth.z);
  assert.ok(fifth.y > first.y);
  const busy = [0, 1, 2, 3].map((n) => cardSlot(pile.gate(0), n, 4));
  assert.equal(new Set(busy.map((p) => p.z)).size, 4);
  assert.equal(new Set(busy.map((p) => p.y)).size, 1);
});
