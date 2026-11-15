import assert from "node:assert/strict";
import { test } from "node:test";
import { CARD_STRIDE, OUTSIDE, StageMotion, planFlights } from "./surveyMotion.ts";
import { PILES, pile, searchingScene, stageScene } from "./surveyScene.ts";
import type { SurveyProgress } from "./surveySteps.ts";

const NAMES = ["triage", "acquire", "parse", "extract", "assess", "score"];
const progress = (counts: [number, number, number][], extra: Partial<SurveyProgress> = {}): SurveyProgress => ({
  iteration: 1, rounds: 2, candidates: 100, collected: true,
  stages: NAMES.map((name, i) => ({ name, done: counts[i]?.[0] ?? 0, pending: counts[i]?.[1] ?? 0, dead: counts[i]?.[2] ?? 0, workers: 4 })),
  ...extra,
});
const piles = (values: Record<number, number>): number[] => {
  const list = new Array<number>(PILES).fill(0);
  for (const [index, n] of Object.entries(values)) list[Number(index)] = n;
  return list;
};
const run = (motion: StageMotion, ms: number): void => { for (let t = 0; t < ms; t += 16) motion.step(16); };

test("完成两篇：闸门里出去两张，排队的补进两张", () => {
  const flights = planFlights(
    piles({ [pile.queue(0)]: 10, [pile.gate(0)]: 4 }),
    piles({ [pile.queue(0)]: 8, [pile.gate(0)]: 4, [pile.done(0)]: 2 }),
  );
  assert.deepEqual(flights, [
    { from: pile.queue(0), to: pile.gate(0), count: 2 },
    { from: pile.gate(0), to: pile.done(0), count: 2 },
  ]);
});

test("经过空着的闸门时合成一次飞行", () => {
  const flights = planFlights(piles({ [pile.queue(2)]: 5 }), piles({ [pile.done(2)]: 5 }));
  assert.deepEqual(flights, [{ from: pile.queue(2), to: pile.done(2), count: 5 }]);
});

test("交给下一阶段：完成的一摞飞到下一个闸门前，留下的不动", () => {
  const flights = planFlights(
    piles({ [pile.done(0)]: 30 }),
    piles({ [pile.done(0)]: 5, [pile.queue(1)]: 21, [pile.gate(1)]: 4 }),
  );
  assert.deepEqual(flights, [
    { from: pile.done(0), to: pile.queue(1), count: 25 },
    { from: pile.queue(1), to: pile.gate(1), count: 4 },
  ]);
});

test("失败的从闸门里拿，不够再从排队里拿，上游补位", () => {
  const flights = planFlights(
    piles({ [pile.queue(1)]: 6, [pile.gate(1)]: 2 }),
    piles({ [pile.queue(1)]: 3, [pile.gate(1)]: 2, [pile.dead(1)]: 3 }),
  );
  assert.deepEqual(flights, [
    { from: pile.gate(1), to: pile.dead(1), count: 2 },
    { from: pile.queue(1), to: pile.dead(1), count: 1 },
    { from: pile.queue(1), to: pile.gate(1), count: 2 },
  ]);
});

test("上游没有来源的增加凭空出现，下游没有去处的减少原地消失", () => {
  const flights = planFlights(piles({ [pile.done(3)]: 4 }), piles({ [pile.queue(1)]: 3 }));
  assert.deepEqual(flights, [
    { from: OUTSIDE, to: pile.queue(1), count: 3 },
    { from: pile.done(3), to: OUTSIDE, count: 4 },
  ]);
});

test("首次显示直接摆好，不回放", () => {
  const motion = new StageMotion();
  const scene = stageScene(progress([[60, 40, 0]]));
  motion.apply(scene, false);
  assert.deepEqual([...motion.counts], scene.cards);
});

test("计数变化后，动画走完时每一摞等于新计数", () => {
  const motion = new StageMotion();
  motion.apply(stageScene(progress([[60, 40, 0]])), false);
  const next = stageScene(progress([[100, 0, 0], [3, 23, 2]]));
  motion.apply(next, false);
  run(motion, 400);
  assert.notDeepEqual([...motion.counts], next.cards);
  run(motion, 12000);
  assert.deepEqual([...motion.counts], next.cards);
});

test("动画没走完又来新计数，最后仍然等于最新计数", () => {
  const motion = new StageMotion();
  motion.apply(stageScene(progress([[10, 90, 0]])), false);
  motion.apply(stageScene(progress([[30, 70, 0]])), false);
  run(motion, 300);
  const last = stageScene(progress([[55, 44, 1]]));
  motion.apply(last, false);
  run(motion, 12000);
  assert.deepEqual([...motion.counts], last.cards);
});

test("减少动态效果时直接跳到新计数", () => {
  const motion = new StageMotion();
  motion.apply(stageScene(progress([[10, 90, 0]])), true);
  const next = stageScene(progress([[30, 70, 0]]));
  motion.apply(next, true);
  assert.deepEqual([...motion.counts], next.cards);
});

test("换轮时清空重摆", () => {
  const motion = new StageMotion();
  motion.apply(stageScene(progress([[100, 0, 0], [28, 0, 0]])), false);
  const second = stageScene(progress([], { iteration: 2, candidates: 40, collected: false }));
  motion.apply(second, false);
  assert.deepEqual([...motion.counts], second.cards);
});

test("写出的卡片数等于各摞之和；检索中有卡片流入，但不计入任何一摞", () => {
  const out = new Float32Array(CARD_STRIDE * 2048);
  const still = new StageMotion();
  const scene = stageScene(progress([[60, 40, 0]]));
  still.apply(scene, false);
  assert.equal(still.write(out), scene.cards.reduce((a, b) => a + b, 0));
  const searching = new StageMotion();
  searching.apply(searchingScene(), false);
  run(searching, 1000);
  assert.ok(searching.write(out) > 0);
  assert.equal(searching.counts.reduce((a, b) => a + b, 0), 0);
  assert.equal(searching.animating, true);
});

test("没有处理中的卡片、没有飞行时停止动画", () => {
  const motion = new StageMotion();
  motion.apply(stageScene(progress([[100, 0, 0], [28, 0, 0], [28, 0, 0], [28, 0, 0], [28, 0, 0], [28, 0, 0]])), false);
  run(motion, 100);
  assert.equal(motion.animating, false);
});
