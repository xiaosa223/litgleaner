import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { api, ApiError, missingModel } from "./api.ts";
import {
  canCancelPrinciple,
  canConfirmPrinciple,
  classifyPrincipleError,
  confirmPrincipleWithSetup,
  describePrincipleEstimate,
  evaluatePrinciplePoll,
  isPrincipleActive,
  shouldPollPrinciple,
  verifiedStepQuote,
  type PrincipleStep,
  type PrincipleView,
} from "./principle.ts";

const makeStep = (overrides: Partial<PrincipleStep> = {}): PrincipleStep => ({
  step_index: 1,
  title: "Step 1",
  caption: "Core mechanism",
  formula: "y = Wx",
  values: [{ label: "x", value: "2" }],
  quote: "The model projects tokens linearly.",
  page: 0,
  verified: true,
  ...overrides,
});

const makeView = (overrides: Partial<PrincipleView> = {}): PrincipleView => ({
  enabled: true,
  configured: true,
  plan_hash: "plan-1",
  estimated_cost_usd: 0.012,
  estimated_image_cost_usd: 0.24,
  cached: null,
  results: { code: null, image_gif: null },
  jobs: { code: "none", image_gif: "none" },
  ...overrides,
});

test("任务状态、轮询与取消守卫严格匹配后端 9 态契约", () => {
  for (const active of ["queued", "running", "retrying"] as const) {
    assert.equal(isPrincipleActive(active), true);
    assert.equal(canConfirmPrinciple(active), false);
  }
  for (const inactive of ["none", "ready", "failed", "cancelled", "configuration_required", "budget_exceeded"] as const) {
    assert.equal(isPrincipleActive(inactive), false);
  }
  assert.equal(canCancelPrinciple("queued"), true);
  assert.equal(canCancelPrinciple("retrying"), true);
  assert.equal(canCancelPrinciple("running"), false);
  assert.equal(canCancelPrinciple("none"), false);

  for (const retryable of ["none", "failed", "cancelled", "configuration_required", "budget_exceeded"] as const) {
    assert.equal(canConfirmPrinciple(retryable), true);
  }
  assert.equal(canConfirmPrinciple("ready"), false);

  assert.equal(
    shouldPollPrinciple(makeView({ jobs: { code: "queued", image_gif: "none" } }), "code", "plan-1"),
    true,
  );
  assert.equal(
    shouldPollPrinciple(makeView({ plan_hash: "plan-2", jobs: { code: "queued", image_gif: "none" } }), "code", "plan-1"),
    false,
  );
  assert.equal(
    shouldPollPrinciple(makeView({ enabled: false, jobs: { code: "queued", image_gif: "none" } }), "code", "plan-1"),
    false,
  );
});

test("evaluatePrinciplePoll 在哈希变化、缺模型、预算不足和终态时停止当前轮询", () => {
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "running", image_gif: "none" } }), "code"),
    { kind: "continue", state: "running" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ plan_hash: "plan-2", jobs: { code: "queued", image_gif: "none" } }), "code"),
    { kind: "plan_changed", nextPlanHash: "plan-2" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "none", image_gif: "configuration_required" } }), "image_gif"),
    { kind: "configuration_required", state: "configuration_required" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "none", image_gif: "budget_exceeded" } }), "image_gif"),
    { kind: "budget_exceeded", state: "budget_exceeded" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "failed", image_gif: "none" } }), "code"),
    { kind: "stopped", state: "failed" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "cancelled", image_gif: "none" } }), "code"),
    { kind: "stopped", state: "cancelled" },
  );
  assert.deepEqual(
    evaluatePrinciplePoll("plan-1", makeView({ jobs: { code: "ready", image_gif: "none" } }), "code"),
    { kind: "stopped", state: "ready" },
  );
});

test("费用预估区分 code 与 image_gif，且复用分镜时提示不重复计分镜费", () => {
  assert.deepEqual(
    describePrincipleEstimate(makeView({ estimated_cost_usd: null }), "code"),
    [{ kind: "storyboard_unknown" }],
  );
  assert.deepEqual(
    describePrincipleEstimate(makeView({ estimated_cost_usd: 0.0004 }), "code"),
    [{ kind: "storyboard_less_than_mill" }],
  );
  assert.deepEqual(
    describePrincipleEstimate(makeView({ estimated_cost_usd: 0.004, estimated_image_cost_usd: 0.24 }), "image_gif"),
    [
      { kind: "storyboard_amount", amount: "0.004" },
      { kind: "image_amount", amount: "0.24" },
    ],
  );
  assert.deepEqual(
    describePrincipleEstimate(makeView({ estimated_cost_usd: 0.012 }), "code"),
    [{ kind: "storyboard_amount", amount: "0.01" }],
  );

  const reusedCodeView = makeView({
    estimated_cost_usd: 0.012,
    estimated_image_cost_usd: 0.12,
    results: {
      code: { id: "r1", mode: "code", title: "T", summary: "S", gif_url: null, steps: [makeStep()] },
      image_gif: null,
    },
  });
  assert.deepEqual(describePrincipleEstimate(reusedCodeView, "image_gif"), [
    { kind: "storyboard_reused" },
    { kind: "image_amount", amount: "0.12" },
  ]);
  assert.deepEqual(
    describePrincipleEstimate(makeView({ estimated_cost_usd: 0.004, estimated_image_cost_usd: null }), "image_gif"),
    [{ kind: "storyboard_amount", amount: "0.004" }, { kind: "image_unknown" }],
  );
});

test("引文核验严格门禁：仅 verified=true 且 quote 非空返回引用，保留 0 基页码", () => {
  assert.deepEqual(verifiedStepQuote(makeStep({ verified: true, quote: "  Exact sentence.  ", page: 0 })), {
    quote: "Exact sentence.",
    page: 0,
  });
  assert.equal(verifiedStepQuote(makeStep({ verified: false, quote: "Should never render", page: 2 })), null);
  assert.equal(verifiedStepQuote(makeStep({ verified: false, quote: "", page: null })), null);
  assert.equal(verifiedStepQuote(makeStep({ verified: true, quote: "   ", page: 1 })), null);

  const componentSource = readFileSync(join(import.meta.dirname, "PrincipleBox.tsx"), "utf-8");
  assert.match(componentSource, /verifiedStepQuote/);
  assert.doesNotMatch(componentSource, /原文对照/);
  assert.match(componentSource, /verifiedQuote\s*&&\s*\(/);
});

test("错误分类覆盖 409/402/422/404 与 409 model_configuration_required 后拉取最新 plan_hash 重试", async () => {
  assert.deepEqual(
    classifyPrincipleError(new ApiError(409, "busy", "principle_busy")),
    { kind: "principle_busy" },
  );
  assert.deepEqual(
    classifyPrincipleError(new ApiError(402, "budget", "budget_exceeded", "principle")),
    { kind: "principle_budget_exceeded" },
  );
  assert.deepEqual(
    classifyPrincipleError(new ApiError(402, "budget", "budget_exceeded", null)),
    { kind: "budget_exceeded" },
  );
  assert.deepEqual(
    classifyPrincipleError(new ApiError(422, "请先配置每帧费用", "invalid_request")),
    { kind: "api_error", message: "请先配置每帧费用" },
  );

  const postedHashes: string[] = [];
  let requestedTask = "";
  let getCount = 0;

  await new Promise<void>((resolve, reject) => {
    void confirmPrincipleWithSetup(
      {
        fetchView: async () => {
          getCount += 1;
          return makeView({ plan_hash: "plan-fresh-after-config" });
        },
        postGenerate: async (_paperId, body) => {
          postedHashes.push(body.plan_hash);
          if (postedHashes.length === 1) {
            throw new ApiError(409, "missing model", "model_configuration_required", "principle");
          }
          return makeView({ plan_hash: body.plan_hash, jobs: { code: "queued", image_gif: "none" } });
        },
        requireModel: (task, resume) => {
          requestedTask = task;
          resume();
        },
        onComplete: () => resolve(),
        onError: reject,
      },
      "paper-1",
      "code",
      "plan-initial",
    );
  });

  assert.equal(requestedTask, "principle");
  assert.equal(getCount, 1);
  assert.deepEqual(postedHashes, ["plan-initial", "plan-fresh-after-config"]);
});

test("principle HTTP 路由与死代码清理契约（settings/get/post 200&202/cancel 200&409）", async () => {
  assert.equal("generateTranslatedPdf" in api, false, "未使用的 generateTranslatedPdf 死代码应删除");

  const originalFetch = globalThis.fetch;
  const calls: { url: string; method: string; body?: string; signal?: AbortSignal | null }[] = [];
  let nextGenerateStatus = 202;
  let nextCancelStatus = 200;

  globalThis.fetch = async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method, body: init?.body ? String(init.body) : undefined, signal: init?.signal });
    if (url === "/api/session") {
      return new Response(JSON.stringify({ csrf_token: "csrf-principle" }), { status: 200 });
    }
    if (url === "/api/settings/principle") {
      return new Response(JSON.stringify({ enabled: method === "PUT" ? JSON.parse(String(init?.body)).enabled : false }), { status: 200 });
    }
    if (url === "/api/papers/p%2F1/principle/cancel") {
      if (nextCancelStatus === 409) {
        return new Response(JSON.stringify({ code: "principle_busy", detail: "交互任务正在执行" }), { status: 409 });
      }
      return new Response(JSON.stringify(makeView({ jobs: { code: "cancelled", image_gif: "none" } })), { status: 200 });
    }
    if (url === "/api/papers/p%2F1/principle") {
      const view = makeView({
        jobs: { code: nextGenerateStatus === 200 ? "ready" : "queued", image_gif: "none" },
      });
      return new Response(JSON.stringify(view), { status: method === "POST" ? nextGenerateStatus : 200 });
    }
    return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
  };

  try {
    assert.deepEqual(await api.principleSetting(), { enabled: false });
    assert.deepEqual(await api.savePrincipleSetting(true), { enabled: true });

    const abort = new AbortController();
    const initial = await api.principle("p/1", abort.signal);
    assert.equal(initial.plan_hash, "plan-1");

    nextGenerateStatus = 202;
    const queued = await api.generatePrinciple("p/1", { plan_hash: "plan-1", mode: "code" });
    assert.equal(queued.jobs.code, "queued");

    nextGenerateStatus = 200;
    const cached = await api.generatePrinciple("p/1", { plan_hash: "plan-1", mode: "code" });
    assert.equal(cached.jobs.code, "ready");

    nextCancelStatus = 200;
    const cancelled = await api.cancelPrinciple("p/1", { plan_hash: "plan-1", mode: "code" });
    assert.equal(cancelled.jobs.code, "cancelled");

    nextCancelStatus = 409;
    await assert.rejects(
      api.cancelPrinciple("p/1", { plan_hash: "plan-1", mode: "code" }),
      (err: unknown) => err instanceof ApiError && err.status === 409 && err.code === "principle_busy",
    );

    globalThis.fetch = async () =>
      new Response(JSON.stringify({ code: "model_configuration_required", detail: "missing", task: "principle" }), { status: 409 });
    await assert.rejects(
      api.generatePrinciple("p/1", { plan_hash: "plan-1", mode: "code" }),
      (err: unknown) => missingModel(err) === "principle",
    );

    const getCall = calls.find((c) => c.url === "/api/papers/p%2F1/principle" && c.method === "GET");
    assert.equal(getCall?.signal, abort.signal);
    const cancelCall = calls.find((c) => c.url === "/api/papers/p%2F1/principle/cancel");
    assert.equal(cancelCall?.method, "POST");
    assert.deepEqual(JSON.parse(cancelCall?.body ?? "{}"), { plan_hash: "plan-1", mode: "code" });
  } finally {
    globalThis.fetch = originalFetch;
  }
});
