import assert from "node:assert/strict";
import test from "node:test";
import { clearPending, readPending, runPending } from "./pending.ts";

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("结果留在组件之外，完成后还能读到", async () => {
  let finish: (value: number) => void = () => undefined;
  runPending("a", () => new Promise<number>((resolve) => { finish = resolve; }));
  assert.deepEqual(readPending("a"), { state: "running" });
  finish(42);
  await tick();
  assert.deepEqual(readPending("a"), { state: "done", value: 42 });
  clearPending("a");
  assert.equal(readPending("a"), null);
});

test("进行中不重复发起，也不能被清掉", async () => {
  let calls = 0;
  let finish: () => void = () => undefined;
  const task = () => { calls += 1; return new Promise<void>((resolve) => { finish = resolve; }); };
  runPending("b", task);
  runPending("b", task);
  clearPending("b");
  assert.equal(calls, 1);
  assert.deepEqual(readPending("b"), { state: "running" });
  finish();
  await tick();
  assert.equal(readPending("b")?.state, "done");
});

test("失败时保留可读的原因", async () => {
  runPending("c", () => Promise.reject(new Error("检索来源失败")));
  await tick();
  assert.deepEqual(readPending("c"), { state: "failed", message: "检索来源失败" });
});
