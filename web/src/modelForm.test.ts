import assert from "node:assert/strict";
import { test } from "node:test";
import {
  applyGateway, applyPreset, catalogSource, chooseModel, probeCeiling, emptyForm, formFromSettings,
  localizedTasks, probeText, taskSummary, toBody, USER_INITIATED_TASKS, type ModelSettingsView,
} from "./modelForm.ts";

const filled = () => ({
  ...applyPreset(emptyForm(), "deepseek"),
  model: " deepseek-chat ",
  apiKey: " sk-test-1234 ",
  inputPrice: "0.3",
  outputPrice: "1.2",
});

test("预设只填协议、地址和结构化方式；价格留空表示未知（ADR 0013）", () => {
  const form = applyPreset(emptyForm(), "deepseek");
  assert.equal(form.protocol, "openai_chat");
  assert.equal(form.baseUrl, "https://api.deepseek.com/v1");
  assert.equal(form.structured, "prompt");
  assert.equal(form.inputPrice, "");
  assert.equal(form.model, "deepseek-chat");
  assert.equal(applyPreset(form, "custom").model, "");
  const result = toBody({ ...form, model: "deepseek-chat", apiKey: "k" });
  assert.ok(result.ok);
  if (!result.ok) return;
  assert.equal(result.body.input_price, null);
  assert.equal(result.body.output_price, null);
});

test("只填一个价格被拒绝：要么都填，要么都留空", () => {
  const result = toBody({ ...filled(), outputPrice: "" });
  assert.equal(result.ok, false);
  if (!result.ok) assert.match(result.error, /都填/);
});

test("合法表单转成接口请求体：去空白、数字化，默认所有任务用同一个模型", () => {
  const result = toBody(filled());
  assert.ok(result.ok);
  if (!result.ok) return;
  assert.equal(result.body.provider, "deepseek");
  assert.equal(result.body.model, "deepseek-chat");
  assert.equal(result.body.api_key, "sk-test-1234");
  assert.equal(result.body.input_price, 0.3);
  assert.equal(result.body.daily_budget_usd, 2);
  assert.equal(result.body.tasks.length, 14);
  assert.ok(result.body.tasks.includes("principle"));
  assert.equal(result.body.base_url, "https://api.deepseek.com/v1");
  assert.equal(result.body.max_tokens_field, "max_tokens");
});

test("免费模型可以填 0；负数、非数字和空任务被拒绝", () => {
  assert.ok(toBody({ ...filled(), inputPrice: "0", outputPrice: "0" }).ok);
  for (const bad of [{ inputPrice: "-1" }, { outputPrice: "abc" }, { dailyBudget: "" }, { tasks: [] }, { model: "" }]) {
    const result = toBody({ ...filled(), ...bad });
    assert.equal(result.ok, false, JSON.stringify(bad));
  }
});

test("需要 key 的提供方缺 key 时提示；已保存过 key 或本地网关可以留空", () => {
  const missing = toBody({ ...filled(), apiKey: "" });
  assert.equal(missing.ok, false);
  const kept = toBody({ ...filled(), apiKey: "", keySaved: true });
  assert.ok(kept.ok);
  if (kept.ok) assert.equal(kept.body.api_key, undefined);
  const local = toBody({ ...applyPreset(emptyForm(), "custom"), model: "qwen", baseUrl: "http://127.0.0.1:8000/v1", inputPrice: "0", outputPrice: "0" });
  assert.ok(local.ok);
});

test("自定义网关必须填 http(s) 地址；官方提供方不发送地址", () => {
  const noUrl = toBody({ ...applyPreset(emptyForm(), "custom"), model: "m", inputPrice: "0", outputPrice: "0" });
  assert.equal(noUrl.ok, false);
  const badUrl = toBody({ ...applyPreset(emptyForm(), "custom"), model: "m", baseUrl: "ftp://x", inputPrice: "0", outputPrice: "0" });
  assert.equal(badUrl.ok, false);
  const official = toBody({ ...applyPreset(emptyForm(), "anthropic"), model: "claude-haiku-5-5", apiKey: "k", inputPrice: "1", outputPrice: "5" });
  assert.ok(official.ok);
  if (official.ok) assert.equal(official.body.base_url, undefined);
  if (official.ok) assert.equal(official.body.max_tokens_field, undefined);
});

const settings: ModelSettingsView = {
  providers: [
    { name: "main", protocol: "fake_llm", enabled: true, base_url: null, credential_set: false, credential_last_four: null, demonstration: true },
    { name: "deepseek", protocol: "openai_chat", enabled: true, base_url: "https://api.deepseek.com/v1", credential_set: true, credential_last_four: "1234", demonstration: false },
  ],
  tasks: [
    { task: "translate", provider: "deepseek", model: "deepseek-chat", ready: true, demonstration: false, daily_budget_usd: 0.5 },
    { task: "ask", provider: "main", model: "fake", ready: true, demonstration: true, daily_budget_usd: null },
    { task: "triage", provider: null, model: null, ready: false, demonstration: false, daily_budget_usd: null },
  ],
  protocols: ["anthropic_messages", "openai_chat", "openai_responses", "gemini"],
  daily_budget_usd: 3,
};

test("已有真实配置时预填它：沿用提供方名、地址、已保存的 key 和价格", () => {
  const form = formFromSettings(settings);
  assert.equal(form.preset, "deepseek");
  assert.equal(form.provider, "deepseek");
  assert.equal(form.model, "deepseek-chat");
  assert.equal(form.keySaved, true);
  assert.equal(form.keyHint, "1234");
  assert.equal(form.dailyBudget, "3");
  assert.equal(form.inputPrice, "");
  const withPrices: ModelSettingsView = {
    ...settings,
    tasks: [{ ...settings.tasks[0], input_price: 0.25, output_price: 1.5 }, ...settings.tasks.slice(1)],
  };
  const restored = formFromSettings(withPrices);
  assert.equal(restored.inputPrice, "0.25");
  assert.equal(restored.outputPrice, "1.5");
});

test("修改已有配置只预选这个提供方的任务和还没有真实模型的任务，不抢走其他提供方的任务", () => {
  const view: ModelSettingsView = { ...settings, tasks: [...settings.tasks,
    { task: "extract", provider: "other", model: "x", ready: true, demonstration: false, daily_budget_usd: null }] };
  const tasks = formFromSettings(view).tasks;
  assert.ok(!tasks.includes("extract"));
  for (const task of ["translate", "ask", "triage"] as const) assert.ok(tasks.includes(task));
});

test("客户端校验与服务端一致：上限、地址里的账号密码", () => {
  assert.equal(toBody({ ...filled(), inputPrice: "2000000" }).ok, false);
  assert.equal(toBody({ ...filled(), maxOutputTokens: "300000" }).ok, false);
  assert.equal(toBody({ ...filled(), baseUrl: "https://user:pw@api.example.com/v1" }).ok, false);
  assert.equal(toBody({ ...filled(), baseUrl: "https://api.example.com/v1?x=1" }).ok, false);
  assert.equal(toBody({ ...filled(), inputPrice: "0x10" }).ok, false);
});

test("任务状态摘要区分已配置、演示模式和未配置", () => {
  const rows = taskSummary(settings);
  assert.deepEqual(rows.map((row) => row.status), ["ready", "demo", "missing"]);
  assert.match(rows[0].label, /翻译/);
});

test("测试结果的文字说明能力、花费和失败原因", () => {
  assert.match(probeText({ ok: true, capabilities: ["structured", "stream"], cost_usd: 0.0001, estimated_usd: 0.0002 }), /连接成功.*结构化.*流式/);
  assert.match(probeText({ ok: false, capabilities: [], cost_usd: 0, estimated_usd: 0, code: "model_connection_failed" }), /连接失败/);
});

test("测试费用上限按两次调用、输出不超过 1024 token 计算；价格没填时不显示", () => {
  assert.equal(probeCeiling({ ...filled(), inputPrice: "1", outputPrice: "10" }), 2 * (128 + 10240) / 1e6);
  assert.equal(probeCeiling({ ...filled(), inputPrice: "1", outputPrice: "10", maxOutputTokens: "300" }), 2 * (128 + 3000) / 1e6);
  assert.equal(probeCeiling({ ...filled(), inputPrice: "" }), null);
});

const CATALOG = [
  { id: "labs/gpt-6-luna", input_price: 0.1, output_price: 0.5 },
  { id: "no-price", input_price: null, output_price: null },
];

test("选中列表里带价格的模型时自动填价格；不带价格时清空为未知", () => {
  const priced = chooseModel({ ...filled(), inputPrice: "9", outputPrice: "9" }, CATALOG, "labs/gpt-6-luna");
  assert.equal(priced.model, "labs/gpt-6-luna");
  assert.equal(priced.inputPrice, "0.1");
  assert.equal(priced.outputPrice, "0.5");
  const unknown = chooseModel(priced, CATALOG, "no-price");
  assert.equal(unknown.inputPrice, "");
  assert.equal(unknown.outputPrice, "");
  const typed = chooseModel({ ...filled(), inputPrice: "3", outputPrice: "4" }, CATALOG, "typed-by-hand");
  assert.equal(typed.model, "typed-by-hand");
  assert.equal(typed.inputPrice, "3", "列表外手填的模型保留用户填的价格");
});

test("只有连接信息齐全时才去拉模型列表", () => {
  const deepseek = applyPreset(emptyForm(), "deepseek");
  assert.equal(catalogSource(deepseek), null, "缺 key");
  assert.deepEqual(catalogSource({ ...deepseek, apiKey: " sk " }), {
    provider: "deepseek", protocol: "openai_chat", api_key: "sk", base_url: "https://api.deepseek.com/v1",
  });
  assert.deepEqual(catalogSource({ ...deepseek, keySaved: true }), {
    provider: "deepseek", protocol: "openai_chat", base_url: "https://api.deepseek.com/v1",
  });
  const custom = applyPreset(emptyForm(), "custom");
  assert.equal(catalogSource(custom), null, "本地网关缺地址");
  assert.equal(catalogSource({ ...custom, baseUrl: "not a url" }), null);
  assert.deepEqual(catalogSource({ ...custom, baseUrl: "http://127.0.0.1:3425/v1" }), {
    provider: "custom", protocol: "openai_chat", base_url: "http://127.0.0.1:3425/v1",
  });
});

test("价格未知时测试费用显示为未知，不显示 $0", () => {
  assert.equal(probeCeiling({ ...filled(), inputPrice: "", outputPrice: "" }), null);
  const text = probeText({ ok: true, capabilities: ["structured"], cost_usd: null, estimated_usd: null });
  assert.match(text, /未知/);
  assert.doesNotMatch(text, /\$0/);
});

test("ChatGPT 订阅预设只选主动任务并拦截后台任务；Magpie 预设填好兼容网关", () => {
  const cg = applyPreset(emptyForm(), "chatgpt_plan");
  assert.equal(cg.protocol, "openai_chatgpt_plan");
  assert.deepEqual(cg.tasks, [...USER_INITIATED_TASKS]);
  assert.ok(toBody({ ...cg, model: "gpt-5.4" }).ok);
  const bad = toBody({ ...cg, model: "gpt-5.4", tasks: ["ask", "triage"] });
  assert.equal(bad.ok, false);
  const gw = applyGateway(emptyForm(), { name: "magpie", base_url: "http://127.0.0.1:3425/v1", port: 3425, suggested_api_key: "magpie-litgleaner" });
  assert.equal(gw.provider, "magpie");
  assert.equal(gw.baseUrl, "http://127.0.0.1:3425/v1");
  assert.equal(gw.apiKey, "magpie-litgleaner");
  assert.equal(gw.maxTokensField, "max_tokens");
});

test("principle 任务纳入本地化列表、主动任务及 task_budgets_usd.principle 校验", () => {
  assert.ok(USER_INITIATED_TASKS.includes("principle"));
  assert.ok(localizedTasks("zh-CN").some((item) => item.task === "principle"));
  assert.ok(localizedTasks("en").some((item) => item.task === "principle" && /Principle/i.test(item.label)));

  const cg = applyPreset(emptyForm(), "chatgpt_plan");
  assert.ok(cg.tasks.includes("principle"));
  assert.ok(toBody({ ...cg, model: "gpt-5.4" }).ok);

  const untouched = toBody(filled());
  assert.ok(untouched.ok);
  if (untouched.ok) assert.equal(untouched.body.task_budgets_usd, undefined);

  const setZero = toBody({ ...filled(), taskBudgets: { principle: "0" } });
  assert.ok(setZero.ok);
  if (setZero.ok) assert.deepEqual(setZero.body.task_budgets_usd, { principle: 0 });

  const setCap = toBody({ ...filled(), taskBudgets: { principle: "0.75" } });
  assert.ok(setCap.ok);
  if (setCap.ok) assert.deepEqual(setCap.body.task_budgets_usd, { principle: 0.75 });

  const cleared = toBody({ ...filled(), taskBudgets: { principle: "" } });
  assert.ok(cleared.ok);
  if (cleared.ok) assert.deepEqual(cleared.body.task_budgets_usd, { principle: null });

  const uncheckedPrinciple = toBody({
    ...filled(),
    tasks: filled().tasks.filter((task) => task !== "principle"),
    taskBudgets: { principle: "0.5" },
  });
  assert.ok(uncheckedPrinciple.ok);
  if (uncheckedPrinciple.ok) assert.equal(uncheckedPrinciple.body.task_budgets_usd, undefined);

  for (const bad of ["-0.1", "abc", "1e3", "Infinity"]) {
    assert.equal(toBody({ ...filled(), taskBudgets: { principle: bad } }).ok, false, bad);
  }
});

test("formFromSettings 回填 principle 单任务预算，并对 ChatGPT 订阅仅勾选允许任务", () => {
  const withPrinciple: ModelSettingsView = {
    ...settings,
    tasks: [
      ...settings.tasks,
      { task: "principle", provider: "deepseek", model: "deepseek-chat", ready: true, demonstration: false, daily_budget_usd: 0.25 },
    ],
  };
  const restored = formFromSettings(withPrinciple);
  assert.equal(restored.taskBudgets.principle, "0.25");

  const summaryEn = taskSummary(withPrinciple, "en");
  const principleSummary = summaryEn.find((row) => row.task === "principle");
  assert.ok(principleSummary);
  assert.equal(principleSummary.status, "ready");
  assert.equal(principleSummary.budget, 0.25);
  assert.match(principleSummary.label, /Principle/i);

  const subscriptionView: ModelSettingsView = {
    providers: [
      { name: "chatgpt_plan", protocol: "openai_chatgpt_plan", enabled: true, base_url: null, credential_set: true, credential_last_four: null, demonstration: false },
    ],
    tasks: [
      { task: "ask", provider: "chatgpt_plan", model: "gpt-5.4", ready: true, demonstration: false, daily_budget_usd: null },
      { task: "principle", provider: null, model: null, ready: false, demonstration: false, daily_budget_usd: 0.4 },
      { task: "triage", provider: null, model: null, ready: false, demonstration: false, daily_budget_usd: null },
    ],
    protocols: ["openai_chatgpt_plan"],
    daily_budget_usd: 2,
    subscription_auth: {
      provider_id: "chatgpt_plan",
      logged_in: true,
      login_in_progress: false,
      error: null,
      allowed_tasks: [...USER_INITIATED_TASKS],
    },
  };
  const subForm = formFromSettings(subscriptionView);
  assert.ok(subForm.tasks.includes("principle"));
  assert.ok(!subForm.tasks.includes("triage"));
  assert.equal(subForm.taskBudgets.principle, "0.4");
});
