// 课题设置：研究描述的编辑表、启用与暂停、按新描述重新筛选已有论文（第 7.1、7.3 节）。
// 纯函数，可单测。接口说明见 docs/TOPIC-DRAFT.md。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import { parseDoi } from "./topicQuery.ts";
import { money, type TopicSummary } from "./topicView.ts";

/** GET /api/topics/{id} */
export interface TopicDetail {
  id: string; name: string; background: string; content: string;
  goals: { id: string; text: string }[]; status: TopicSummary["status"]; terms: number;
  seed_dois?: string[];
  seed_collection?: string | null;
}

export interface ProfileForm {
  name: string; background: string; content: string; goals: { id: string | null; text: string }[];
  seed_dois?: string[];
  seed_collection?: string;
}

export interface ProfileBody {
  name: string; background: string; content: string; goals: { id: string | null; text: string }[];
  seed_dois?: string[];
  seed_collection?: string | null;
}

export interface BackfillPlan { papers: number; estimated_usd: number | null; plan: string; held?: number }

/** 与服务端的校验一致（server/topic_settings.py） */
export const LIMITS = { name: 100, text: 8000, goal: 1000, goals: 20 } as const;

export const formFrom = (topic: TopicDetail): ProfileForm => ({
  name: topic.name, background: topic.background, content: topic.content,
  goals: topic.goals.map((goal) => ({ id: goal.id, text: goal.text })),
  ...(topic.seed_dois !== undefined ? { seed_dois: [...topic.seed_dois] } : {}),
  ...(topic.seed_collection !== undefined ? { seed_collection: topic.seed_collection ?? "" } : {}),
});

const clean = (form: ProfileForm): ProfileBody => ({
  name: form.name.trim(), background: form.background.trim(), content: form.content.trim(),
  goals: form.goals.map((goal) => ({ id: goal.id, text: goal.text.trim() })).filter((goal) => goal.text),
  ...(form.seed_dois !== undefined ? { seed_dois: form.seed_dois.map((d) => d.trim()).filter(Boolean) } : {}),
  ...(form.seed_collection !== undefined ? { seed_collection: form.seed_collection.trim() || null } : {}),
});

export function addSeedDoi(
  current: readonly string[],
  raw: string,
  ui: UILanguage = getUILanguage(),
): { dois: string[]; error: string | null } {
  const s = MESSAGES[ui].topicSettings;
  const doi = parseDoi(raw);
  if (!doi) return { dois: [...current], error: s.invalidSeedDoi };
  if (current.includes(doi)) return { dois: [...current], error: s.duplicateSeedDoi };
  if (current.length >= 20) return { dois: [...current], error: s.maxSeedDois };
  return { dois: [...current, doi], error: null };
}

export const isDirty = (form: ProfileForm, topic: TopicDetail) =>
  JSON.stringify(clean(form)) !== JSON.stringify(clean(formFrom(topic)));

export function profileBody(
  form: ProfileForm,
  ui: UILanguage = getUILanguage(),
): { body: ProfileBody | null; error: string | null } {
  const s = MESSAGES[ui].topicSettings;
  const body = clean(form);
  const missing = [[s.fieldName, body.name], [s.fieldBackground, body.background], [s.fieldContent, body.content]].find(([, value]) => !value);
  if (missing) return { body: null, error: formatMessage(s.missingField, { field: missing[0] }) };
  if (body.goals.length === 0) return { body: null, error: s.needOneGoal };
  if (body.name.length > LIMITS.name) return { body: null, error: formatMessage(s.maxNameLen, { max: LIMITS.name }) };
  if (body.goals.length > LIMITS.goals) return { body: null, error: formatMessage(s.maxGoals, { max: LIMITS.goals }) };
  if (body.goals.some((goal) => goal.text.length > LIMITS.goal)) return { body: null, error: formatMessage(s.maxGoalLen, { max: LIMITS.goal }) };
  if ([body.background, body.content].some((text) => text.length > LIMITS.text)) return { body: null, error: formatMessage(s.maxTextLen, { max: LIMITS.text }) };
  return { body, error: null };
}

export function settingsError(message: string, ui: UILanguage = getUILanguage()): string {
  const errors = MESSAGES[ui].topicSettings.errors as Record<string, string>;
  return errors[message] ?? message;
}

export function backfillText(plan: BackfillPlan, ui: UILanguage = getUILanguage()): string {
  const s = MESSAGES[ui].topicSettings;
  const held = plan.held ? formatMessage(s.backfillHeld, { n: plan.held }) : "";
  if (plan.papers === 0) return held || s.backfillZero;
  const cost = plan.estimated_usd === null ? s.backfillCostUnknown : formatMessage(s.backfillCostApprox, { amount: money(plan.estimated_usd, ui) });
  return formatMessage(s.backfillPlanSummary, { papers: plan.papers, cost, held });
}
