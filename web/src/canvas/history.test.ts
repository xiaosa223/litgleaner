import assert from "node:assert/strict";
import { test } from "node:test";
import { diffPatch, emptyHistory, inverse, record, stepBack, stepForward, type Command } from "./history.ts";

test("逆命令：增删互逆，修改交换前后，批量倒序", () => {
  const batch: Command = { kind: "batch", steps: [{ kind: "node-restore", id: "n" }, { kind: "edge-restore", id: "e" }] };
  assert.deepEqual(inverse(batch), { kind: "batch", steps: [{ kind: "edge-delete", id: "e" }, { kind: "node-delete", id: "n" }] });
  assert.deepEqual(inverse({ kind: "node-patch", id: "n", before: { text: "a" }, after: { text: "b" } }), { kind: "node-patch", id: "n", before: { text: "b" }, after: { text: "a" } });
  assert.deepEqual(inverse(inverse(batch)), batch);
});

test("撤销后重做回到原命令，新操作清空重做栈", () => {
  const add: Command = { kind: "node-restore", id: "n" };
  let history = record(emptyHistory, add);
  const back = stepBack(history);
  assert.deepEqual(back?.run, { kind: "node-delete", id: "n" });
  history = back!.history;
  const forward = stepForward(history);
  assert.deepEqual(forward?.run, add);
  history = record(history, { kind: "edge-delete", id: "e" });
  assert.equal(stepForward(history), null);
});

test("只记录真正改了的字段", () => {
  assert.equal(diffPatch({ text: "a", tag: "idea" }, { text: "a" }), null);
  assert.deepEqual(diffPatch({ text: "a", tag: "idea" }, { text: "b", tag: "idea" }), { before: { text: "a" }, after: { text: "b" } });
});
