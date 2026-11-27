import assert from "node:assert/strict";
import { test } from "node:test";
import { api, ApiError } from "./api.ts";

test("会话问答 API 合同：CSRF、编码后的路径、零基页码、幂等请求和关联批注（ADR 0019）", async () => {
  const original = globalThis.fetch;
  const calls: { url: string; options?: RequestInit }[] = [];
  const result = { question: { id: "q/1" }, state: "queued", answer: null, thread_id: "t/1" };
  globalThis.fetch = async (path, options) => {
    const url = String(path);
    calls.push({ url, options });
    const json = url === "/api/session" ? { csrf_token: "test-csrf" } : options?.method === "POST" || url.includes("/api/qa/questions/") ? result : [];
    return new Response(JSON.stringify(json), { status: options?.method === "POST" ? 202 : 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    await api.qaThreads({ scope: "paper", paperId: "p/1" });
    await api.qaThreads({ scope: "library" });
    await api.qaThreads({ scope: "canvas", canvasId: "c/1" });
    await api.createQaThread({ scope: "paper", paperId: "p/1" });
    await api.createQaThread({ scope: "canvas", canvasId: "c/1" });
    const abort = new AbortController();
    await api.qaMessages("t/1", abort.signal);
    const body = { text: "问题", selection: "Author quote", page: 0, request_id: "same-request" };
    assert.deepEqual(await api.ask("t/1", body), result);
    await api.ask("t/1", body);
    await api.saveQa("q/1");
    await api.renameQaThread("t/1", "新标题");
    assert.equal(calls[0].url, "/api/qa/threads?scope=paper&paper_id=p%2F1");
    assert.equal(calls[1].url, "/api/qa/threads?scope=library");
    assert.equal(calls[2].url, "/api/qa/threads?scope=canvas&canvas_id=c%2F1");
    const messages = calls.find((call) => call.url.endsWith("/messages?limit=100"));
    assert.equal(messages?.url, "/api/qa/threads/t%2F1/messages?limit=100");
    assert.equal(messages?.options?.signal, abort.signal);
    const posts = calls.filter((call) => call.options?.method === "POST");
    assert.deepEqual(JSON.parse(String(posts[0].options?.body)), { scope: "paper", paper_id: "p/1" });
    assert.deepEqual(JSON.parse(String(posts[1].options?.body)), { scope: "canvas", canvas_id: "c/1" });
    assert.equal(posts[2].url, "/api/qa/threads/t%2F1/messages");
    assert.equal((posts[2].options?.headers as Record<string, string>)["X-CSRF-Token"], "test-csrf");
    assert.deepEqual(JSON.parse(String(posts[2].options?.body)), body);
    assert.equal(posts[2].options?.body, posts[3].options?.body);
    assert.equal(posts[4].url, "/api/qa/questions/q%2F1/annotation");
    const patch = calls.find((call) => call.options?.method === "PATCH");
    assert.equal(patch?.url, "/api/qa/threads/t%2F1");
    assert.equal(api.qaEventsUrl("q/1"), "/api/qa/questions/q%2F1/events");
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: "选区必须存在于原页" }), { status: 422 });
    await assert.rejects(api.ask("t/1", body), (error: unknown) => error instanceof ApiError && error.status === 422 && error.message === "选区必须存在于原页");
  } finally { globalThis.fetch = original; }
});
