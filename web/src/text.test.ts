import assert from "node:assert/strict";
import { test } from "node:test";
import { splitTextWithInteractive } from "./textSpans.ts";

test("英文概念按词边界匹配，VM 不误匹配到 SVM 内部", () => {
  const spans = splitTextWithInteractive(
    "We compare SVM against VM on this task.",
    [{ term: "VM", conceptId: "c-vm" }],
  );
  assert.deepEqual(spans, [
    { kind: "plain", text: "We compare SVM against " },
    { kind: "term", text: "VM", conceptId: "c-vm" },
    { kind: "plain", text: " on this task." },
  ]);
});

test("更长的概念名优先匹配，且不拆分已命中的词", () => {
  const spans = splitTextWithInteractive(
    "Self-Attention extends Attention.",
    [
      { term: "Attention", conceptId: "c-att" },
      { term: "Self-Attention", conceptId: "c-self" },
    ],
  );
  assert.deepEqual(spans, [
    { kind: "term", text: "Self-Attention", conceptId: "c-self" },
    { kind: "plain", text: " extends " },
    { kind: "term", text: "Attention", conceptId: "c-att" },
    { kind: "plain", text: "." },
  ]);
});

test("只把在文献引文列表中的方括号数字标为可点引文", () => {
  const spans = splitTextWithInteractive(
    "See prior work [3, 12] and interval [0, 1].",
    [],
    new Set(["3", "12"]),
  );
  assert.deepEqual(spans, [
    { kind: "plain", text: "See prior work " },
    { kind: "plain", text: "[" },
    { kind: "citation", text: "3", ref: "3" },
    { kind: "plain", text: "," },
    { kind: "plain", text: " " },
    { kind: "citation", text: "12", ref: "12" },
    { kind: "plain", text: "]" },
    { kind: "plain", text: " and interval [0, 1]." },
  ]);
});
