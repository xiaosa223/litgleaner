// 模型原地配置的纯逻辑：预设、表单校验、请求体、状态摘要（第 15.4、15.5 节，docs/MODEL-SETUP.md）。
// 预设只填协议和地址；模型名从提供方的列表里选，价格能从列表读到就自动填，读不到就留空记为未知（ADR 0013）。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export type ModelTask = "triage" | "extract" | "assess" | "translate" | "ask" | "map" | "outline" | "relate" | "draft" | "guide" | "principle" | "evaluate" | "profile" | "review";

export const USER_INITIATED_TASKS: readonly ModelTask[] = [
  "translate", "ask", "guide", "principle", "evaluate", "profile", "draft", "map", "outline",
];

const TASK_ORDER: readonly ModelTask[] = [
  "translate", "ask", "guide", "principle", "evaluate", "profile", "draft",
  "triage", "extract", "assess", "map", "outline", "relate", "review",
];

export const localizedTasks = (ui: UILanguage = getUILanguage()): { task: ModelTask; label: string; hint: string }[] => {
  const table = MESSAGES[ui].modelSetup.tasks;
  return TASK_ORDER.map((task) => ({ task, label: table[task].label, hint: table[task].hint }));
};

export const TASKS: { task: ModelTask; label: string; hint: string }[] = localizedTasks("zh-CN");
const ALL_TASKS: ModelTask[] = [...TASK_ORDER];
export const taskLabel = (task: string, ui: UILanguage = getUILanguage()) =>
  localizedTasks(ui).find((item) => item.task === task)?.label ?? task;

export type PresetId = "deepseek" | "zhipu" | "openai" | "chatgpt_plan" | "anthropic" | "gemini" | "custom";

export type MaxTokensField = "max_tokens" | "max_completion_tokens" | ""; // 空串：沿用已有配置或协议默认

export interface Preset {
  id: PresetId;
  name: string;
  note: string;
  protocol: string;
  baseUrl: string; // 空串表示用官方默认地址
  structured: "native" | "prompt";
  maxTokensField: MaxTokensField; // 兼容接口常只认 max_tokens
  model: string; // 有把握的默认模型名；没有把握时留空
  modelHint: string;
  keyUrl: string | null;
  priceUrl: string | null;
  needsKey: boolean;
}

const PRESET_SPECS: readonly Omit<Preset, "name" | "note" | "modelHint">[] = [
  {
    id: "deepseek", protocol: "openai_chat",
    baseUrl: "https://api.deepseek.com/v1", structured: "prompt", maxTokensField: "max_tokens", model: "deepseek-chat",
    keyUrl: "https://platform.deepseek.com/", priceUrl: "https://api-docs.deepseek.com/quick_start/pricing", needsKey: true,
  },
  {
    id: "zhipu", protocol: "openai_chat",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4", structured: "prompt", maxTokensField: "max_tokens", model: "",
    keyUrl: "https://open.bigmodel.cn/", priceUrl: "https://open.bigmodel.cn/", needsKey: true,
  },
  {
    id: "openai", protocol: "openai_responses",
    baseUrl: "", structured: "native", maxTokensField: "", model: "",
    keyUrl: "https://platform.openai.com/api-keys", priceUrl: "https://openai.com/api/pricing/", needsKey: true,
  },
  {
    id: "chatgpt_plan", protocol: "openai_chatgpt_plan",
    baseUrl: "", structured: "native", maxTokensField: "", model: "gpt-5.4",
    keyUrl: null, priceUrl: null, needsKey: false,
  },
  {
    id: "anthropic", protocol: "anthropic_messages",
    baseUrl: "", structured: "native", maxTokensField: "", model: "",
    keyUrl: "https://console.anthropic.com/", priceUrl: "https://www.anthropic.com/pricing", needsKey: true,
  },
  {
    id: "gemini", protocol: "gemini",
    baseUrl: "", structured: "native", maxTokensField: "", model: "",
    keyUrl: "https://aistudio.google.com/apikey", priceUrl: "https://ai.google.dev/pricing", needsKey: true,
  },
  {
    id: "custom", protocol: "openai_chat",
    baseUrl: "", structured: "prompt", maxTokensField: "max_tokens", model: "",
    keyUrl: null, priceUrl: null, needsKey: false,
  },
];

export const localizedPresets = (ui: UILanguage = getUILanguage()): Preset[] => {
  const table = MESSAGES[ui].modelSetup.presets;
  return PRESET_SPECS.map((spec) => ({ ...spec, ...table[spec.id] }));
};

export const PRESETS: Preset[] = localizedPresets("zh-CN");
export const preset = (id: PresetId, ui: UILanguage = getUILanguage()): Preset => {
  const list = localizedPresets(ui);
  return list.find((item) => item.id === id) ?? list[list.length - 1];
};

export interface ModelForm {
  preset: PresetId;
  provider: string;
  protocol: string;
  model: string;
  baseUrl: string;
  apiKey: string;
  keySaved: boolean; // 这个提供方已经存过 key，留空表示沿用
  keyHint: string | null; // 已存 key 的末四位
  inputPrice: string;
  outputPrice: string;
  dailyBudget: string;
  tasks: ModelTask[];
  taskBudgets: Partial<Record<ModelTask, string>>;
  structured: "native" | "prompt";
  maxTokensField: MaxTokensField;
  maxOutputTokens: string;
}

export const emptyForm = (): ModelForm => applyPreset({
  preset: "deepseek", provider: "", protocol: "", model: "", baseUrl: "", apiKey: "", keySaved: false, keyHint: null,
  inputPrice: "", outputPrice: "", dailyBudget: "2", tasks: [...ALL_TASKS], taskBudgets: {},
  structured: "prompt", maxTokensField: "", maxOutputTokens: "4000",
}, "deepseek");

/** 换预设：改协议、地址、结构化方式和提供方名；模型名、价格、key 清空，避免把上一家的值带过去。 */
export function applyPreset(form: ModelForm, id: PresetId): ModelForm {
  const item = preset(id);
  return {
    ...form, preset: id, provider: id, protocol: item.protocol, baseUrl: item.baseUrl, structured: item.structured, maxTokensField: item.maxTokensField,
    model: item.model, apiKey: "", keySaved: false, keyHint: null, inputPrice: "", outputPrice: "",
    tasks: id === "chatgpt_plan" ? [...USER_INITIATED_TASKS] : [...ALL_TASKS],
  };
}

export interface LocalGatewayView {
  name: string;
  base_url: string;
  port: number;
  suggested_api_key: string;
}
export interface SubscriptionAuthView {
  provider_id: string;
  logged_in: boolean;
  login_in_progress: boolean;
  error: string | null;
  allowed_tasks: string[];
}
export function applyGateway(form: ModelForm, gateway: LocalGatewayView): ModelForm {
  return {
    ...applyPreset(form, "custom"),
    provider: gateway.name,
    baseUrl: gateway.base_url,
    apiKey: gateway.suggested_api_key,
    maxTokensField: "max_tokens",
    structured: "prompt",
  };
}

export interface ModelProviderView {
  name: string; protocol: string; enabled: boolean; base_url: string | null;
  credential_set: boolean; credential_last_four: string | null; demonstration: boolean;
}
export interface ModelTaskView {
  task: string; provider: string | null; model: string | null; ready: boolean;
  demonstration: boolean; daily_budget_usd: number | null;
  input_price?: number | null; output_price?: number | null;
}
export interface ModelSettingsView {
  providers: ModelProviderView[]; tasks: ModelTaskView[]; protocols: string[]; daily_budget_usd: number;
  local_gateway?: LocalGatewayView | null;
  subscription_auth?: SubscriptionAuthView | null;
}
// cost_usd / estimated_usd 为 null：价格未知
export interface ProbeResult { ok: boolean; capabilities: string[]; cost_usd: number | null; estimated_usd: number | null; code?: string | null }

/** 提供方列出的模型；价格单位美元/百万 token，null 表示读不到（未知）。 */
export interface CatalogModel { id: string; input_price: number | null; output_price: number | null }
export interface CatalogResult { models: CatalogModel[]; code?: string | null }
export interface CatalogBody { provider: string; protocol: string; api_key?: string; base_url?: string }

export interface ModelBody {
  provider: string; protocol: string; model: string; tasks: ModelTask[];
  input_price: number | null; output_price: number | null; api_key?: string; base_url?: string;
  daily_budget_usd: number; max_output_tokens: number; structured: "native" | "prompt";
  max_tokens_field?: "max_tokens" | "max_completion_tokens";
  task_budgets_usd?: Partial<Record<ModelTask, number | null>>;
}

const presetFor = (provider: ModelProviderView): PresetId => {
  const known = PRESETS.find((item) => item.id === provider.name && item.protocol === provider.protocol);
  if (known) return known.id;
  const byUrl = PRESETS.find((item) => item.baseUrl && item.baseUrl === provider.base_url);
  return byUrl?.id ?? "custom";
};

function budgetsFromSettings(view: ModelSettingsView): Partial<Record<ModelTask, string>> {
  const out: Partial<Record<ModelTask, string>> = {};
  for (const row of view.tasks) {
    if (ALL_TASKS.includes(row.task as ModelTask) && row.daily_budget_usd !== null && row.daily_budget_usd !== undefined) {
      out[row.task as ModelTask] = String(row.daily_budget_usd);
    }
  }
  return out;
}

/** 已有真实（非演示）配置时以它为起点；价格接口不返回，需要重新确认。 */
export function formFromSettings(view: ModelSettingsView): ModelForm {
  const taskBudgets = budgetsFromSettings(view);
  const base = { ...emptyForm(), dailyBudget: String(view.daily_budget_usd), taskBudgets };
  const task = view.tasks.find((item) => item.ready && !item.demonstration && item.provider);
  const provider = task && view.providers.find((item) => item.name === task.provider);
  if (!task || !provider) return base;
  const id = presetFor(provider);
  const allowedSet = provider.protocol === "openai_chatgpt_plan"
    ? new Set(
      (view.subscription_auth?.allowed_tasks?.length ? view.subscription_auth.allowed_tasks : USER_INITIATED_TASKS)
        .filter((name): name is ModelTask => ALL_TASKS.includes(name as ModelTask)),
    )
    : null;
  // 只预选这个提供方的任务和还没有真实模型的任务；其他提供方的任务保持原样
  const tasks = ALL_TASKS.filter((name) => {
    if (allowedSet && !allowedSet.has(name)) return false;
    const row = view.tasks.find((item) => item.task === name);
    return !row || row.provider === provider.name || !row.ready || row.demonstration;
  });
  return {
    ...applyPreset(base, id),
    tasks,
    taskBudgets,
    provider: provider.name,
    protocol: provider.protocol,
    baseUrl: provider.base_url ?? "",
    model: task.model ?? "",
    inputPrice: task.input_price != null ? String(task.input_price) : "",
    outputPrice: task.output_price != null ? String(task.output_price) : "",
    maxTokensField: "",
    keySaved: provider.credential_set,
    keyHint: provider.credential_last_four,
  };
}

// 与服务端 ModelBody 的上限一致；只接受普通小数，拒绝 0x10、1e3 这类写法
const LIMIT = 1_000_000;
const number = (text: string, max = LIMIT): number | null => {
  const trimmed = text.trim();
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
  const value = Number(trimmed);
  return value <= max ? value : null;
};

/** 与服务端一致：http(s)、有主机名，不带账号密码、查询参数和片段。 */
function validUrl(text: string): boolean {
  try {
    const url = new URL(text);
    return ["http:", "https:"].includes(url.protocol) && !!url.hostname &&
      !url.username && !url.password && !url.search && !url.hash && !text.includes("#") && !text.includes("?");
  } catch {
    return false;
  }
}

export type BodyResult = { ok: true; body: ModelBody } | { ok: false; error: string };

export function toBody(form: ModelForm, ui: UILanguage = getUILanguage()): BodyResult {
  const v = MESSAGES[ui].modelSetup.validation;
  const item = preset(form.preset, ui);
  const model = form.model.trim();
  const key = form.apiKey.trim();
  const url = form.baseUrl.trim();
  const unpriced = !form.inputPrice.trim() && !form.outputPrice.trim();
  const inputPrice = unpriced ? null : number(form.inputPrice);
  const outputPrice = unpriced ? null : number(form.outputPrice);
  const budget = number(form.dailyBudget);
  const tokens = number(form.maxOutputTokens, 200_000);
  if (!model) return { ok: false, error: v.missingModel };
  if (item.needsKey && !key && !form.keySaved) return { ok: false, error: v.missingKey };
  if (url && !validUrl(url)) return { ok: false, error: v.invalidUrl };
  if (!url && form.preset === "custom") return { ok: false, error: v.missingCustomUrl };
  if (!unpriced && (!form.inputPrice.trim() || !form.outputPrice.trim())) return { ok: false, error: v.missingOnePrice };
  if (!unpriced && (inputPrice === null || outputPrice === null)) return { ok: false, error: v.invalidPrices };
  if (budget === null) return { ok: false, error: v.invalidDailyBudget };
  if (tokens === null || tokens < 128 || !Number.isInteger(tokens)) return { ok: false, error: v.invalidMaxTokens };
  if (form.tasks.length === 0) return { ok: false, error: v.missingTasks };
  if (form.protocol === "openai_chatgpt_plan" && form.tasks.some((t) => !USER_INITIATED_TASKS.includes(t))) {
    return { ok: false, error: v.subscriptionBackgroundNotAllowed };
  }
  const taskBudgets: Partial<Record<ModelTask, number | null>> = {};
  for (const [rawTask, rawValue] of Object.entries(form.taskBudgets ?? {})) {
    const taskName = rawTask as ModelTask;
    if (!form.tasks.includes(taskName) || rawValue === undefined) continue;
    const trimmed = rawValue.trim();
    if (!trimmed) {
      taskBudgets[taskName] = null;
      continue;
    }
    const parsed = number(trimmed);
    if (parsed === null) {
      return {
        ok: false,
        error: formatMessage(v.invalidTaskBudget, { task: taskLabel(taskName, ui) }),
      };
    }
    taskBudgets[taskName] = parsed;
  }
  const body: ModelBody = {
    provider: form.provider, protocol: form.protocol, model, tasks: form.tasks,
    input_price: inputPrice, output_price: outputPrice, daily_budget_usd: budget,
    max_output_tokens: tokens, structured: form.structured,
  };
  if (key) body.api_key = key;
  if (url) body.base_url = url;
  if (form.maxTokensField && form.protocol === "openai_chat") body.max_tokens_field = form.maxTokensField;
  if (Object.keys(taskBudgets).length > 0) body.task_budgets_usd = taskBudgets;
  return { ok: true, body };
}

export type TaskStatus = "ready" | "demo" | "missing";
export function taskSummary(view: ModelSettingsView, ui: UILanguage = getUILanguage()): { task: string; label: string; status: TaskStatus; model: string | null; budget: number | null }[] {
  return view.tasks.map((item) => ({
    task: item.task,
    label: taskLabel(item.task, ui),
    status: !item.ready ? "missing" : item.demonstration ? "demo" : "ready",
    model: item.model,
    budget: item.daily_budget_usd,
  }));
}

/** 连接测试的费用上限：最多两次调用，每次输入约 128、输出不超过 1024 token（与服务端一致）。 */
export function probeCeiling(form: ModelForm): number | null {
  const input = number(form.inputPrice);
  const output = number(form.outputPrice);
  const limit = number(form.maxOutputTokens);
  if (input === null || output === null || limit === null) return null;
  return (2 * (128 * input + Math.min(limit, 1024) * output)) / 1_000_000;
}

const usd = (value: number) => `$${value < 0.01 ? value.toFixed(4) : value.toFixed(2)}`;

export function probeText(result: ProbeResult, ui: UILanguage = getUILanguage()): string {
  const p = MESSAGES[ui].modelSetup.probe;
  const abilities = result.capabilities.map((name) => (name === "structured" ? p.capStructured : name === "stream" ? p.capStream : name));
  const cost = result.cost_usd === null ? p.costUnknown : formatMessage(p.costAmount, { usd: usd(result.cost_usd) });
  if (result.ok) {
    const caps = abilities.length ? formatMessage(p.capsPrefix, { list: abilities.join(p.capJoiner) }) : "";
    return formatMessage(p.okLine, { caps, cost });
  }
  const shownCost = result.cost_usd === null || result.cost_usd > 0 ? cost : "";
  return formatMessage(p.failLine, { cost: shownCost }).trimEnd();
}

/** 连接信息齐全时返回列模型的请求体，否则 null（不去请求）。 */
export function catalogSource(form: ModelForm): CatalogBody | null {
  const item = preset(form.preset);
  const key = form.apiKey.trim();
  const url = form.baseUrl.trim();
  if (item.needsKey && !key && !form.keySaved) return null;
  if (url ? !validUrl(url) : form.preset === "custom") return null;
  const body: CatalogBody = { provider: form.provider, protocol: form.protocol };
  if (key) body.api_key = key;
  if (url) body.base_url = url;
  return body;
}

const priceText = (value: number | null) => (value === null ? "" : String(value));

/** 改模型名：命中列表时用列表里的价格（读不到就清空为未知）；列表外手填的保留用户填的价格。 */
export function chooseModel(form: ModelForm, catalog: CatalogModel[], id: string): ModelForm {
  const found = catalog.find((item) => item.id === id.trim());
  if (!found) return { ...form, model: id };
  return { ...form, model: id, inputPrice: priceText(found.input_price), outputPrice: priceText(found.output_price) };
}
