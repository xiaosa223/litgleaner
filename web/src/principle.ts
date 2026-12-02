// 原理解说动画的前端契约与纯状态机（不依赖 React/DOM，供 PrincipleBox 与单元测试共用）。
import { ApiError, missingModel } from "./api.ts";

export type PrincipleMode = "code" | "image_gif";

export type PrincipleJobState =
  | "none"
  | "queued"
  | "running"
  | "retrying"
  | "ready"
  | "failed"
  | "cancelled"
  | "configuration_required"
  | "budget_exceeded";

export interface PrincipleValue {
  label: string;
  value: string;
}

export interface PrincipleStep {
  step_index: number;
  title: string;
  caption: string;
  formula: string | null;
  values: PrincipleValue[];
  quote: string;
  page: number | null;
  verified: boolean;
}

export interface PrincipleResult {
  id: string;
  mode: PrincipleMode;
  title: string;
  summary: string;
  gif_url: string | null;
  steps: PrincipleStep[];
}

export interface PrincipleView {
  enabled: boolean;
  configured: boolean;
  plan_hash: string;
  estimated_cost_usd: number | null;
  estimated_image_cost_usd: number | null;
  cached: PrincipleResult | null;
  results: Record<PrincipleMode, PrincipleResult | null>;
  jobs: Record<PrincipleMode, PrincipleJobState>;
}

export interface VerifiedPrincipleQuote {
  quote: string;
  page: number | null;
}

export type PrinciplePollTransition =
  | { kind: "continue"; state: PrincipleJobState }
  | { kind: "plan_changed"; nextPlanHash: string }
  | { kind: "configuration_required"; state: "configuration_required" }
  | { kind: "budget_exceeded"; state: "budget_exceeded" }
  | { kind: "stopped"; state: PrincipleJobState };

export type PrincipleEstimateItem =
  | { kind: "storyboard_reused" }
  | { kind: "storyboard_unknown" }
  | { kind: "storyboard_less_than_mill" }
  | { kind: "storyboard_amount"; amount: string }
  | { kind: "image_unknown" }
  | { kind: "image_less_than_mill" }
  | { kind: "image_amount"; amount: string };

export type PrincipleErrorKind =
  | { kind: "principle_busy" }
  | { kind: "principle_budget_exceeded" }
  | { kind: "budget_exceeded" }
  | { kind: "api_error"; message: string }
  | { kind: "unknown" };

export const PRINCIPLE_POLL_MS = 1500;

const ACTIVE_STATES = new Set<PrincipleJobState>(["queued", "running", "retrying"]);
const CANCELABLE_STATES = new Set<PrincipleJobState>(["queued", "retrying"]);
const CONFIRMABLE_STATES = new Set<PrincipleJobState>([
  "none",
  "failed",
  "cancelled",
  "configuration_required",
  "budget_exceeded",
]);

export function isPrincipleActive(state: PrincipleJobState): boolean {
  return ACTIVE_STATES.has(state);
}

export function canCancelPrinciple(state: PrincipleJobState): boolean {
  return CANCELABLE_STATES.has(state);
}

export function canConfirmPrinciple(state: PrincipleJobState): boolean {
  return CONFIRMABLE_STATES.has(state);
}

export function hasPlanHashChanged(expectedPlanHash: string | null, nextView: PrincipleView): boolean {
  return expectedPlanHash !== null && expectedPlanHash !== nextView.plan_hash;
}

export function shouldPollPrinciple(
  view: PrincipleView | null,
  mode: PrincipleMode,
  expectedPlanHash: string | null,
): boolean {
  if (!view || !view.enabled) return false;
  if (hasPlanHashChanged(expectedPlanHash, view)) return false;
  return isPrincipleActive(view.jobs[mode]);
}

export function evaluatePrinciplePoll(
  expectedPlanHash: string,
  nextView: PrincipleView,
  mode: PrincipleMode,
): PrinciplePollTransition {
  if (!nextView.enabled) {
    return { kind: "stopped", state: "none" };
  }
  if (hasPlanHashChanged(expectedPlanHash, nextView)) {
    return { kind: "plan_changed", nextPlanHash: nextView.plan_hash };
  }
  const state = nextView.jobs[mode];
  if (state === "configuration_required") {
    return { kind: "configuration_required", state };
  }
  if (state === "budget_exceeded") {
    return { kind: "budget_exceeded", state };
  }
  if (isPrincipleActive(state)) {
    return { kind: "continue", state };
  }
  return { kind: "stopped", state };
}

export function formatPrincipleUsd(usd: number): string {
  return usd < 0.01 ? usd.toFixed(3) : usd.toFixed(2);
}

export function describePrincipleEstimate(view: PrincipleView, mode: PrincipleMode): PrincipleEstimateItem[] {
  const items: PrincipleEstimateItem[] = [];
  if (mode === "image_gif" && view.results.code !== null) {
    items.push({ kind: "storyboard_reused" });
  } else if (view.estimated_cost_usd === null) {
    items.push({ kind: "storyboard_unknown" });
  } else if (view.estimated_cost_usd < 0.001) {
    items.push({ kind: "storyboard_less_than_mill" });
  } else {
    items.push({ kind: "storyboard_amount", amount: formatPrincipleUsd(view.estimated_cost_usd) });
  }

  if (mode === "image_gif") {
    if (view.estimated_image_cost_usd === null) {
      items.push({ kind: "image_unknown" });
    } else if (view.estimated_image_cost_usd < 0.001) {
      items.push({ kind: "image_less_than_mill" });
    } else {
      items.push({ kind: "image_amount", amount: formatPrincipleUsd(view.estimated_image_cost_usd) });
    }
  }
  return items;
}

/** 引文严格核验（docs/ARCHITECTURE.md 12.1）：仅 verified === true 且 quote 非空时允许渲染。 */
export function verifiedStepQuote(step: PrincipleStep): VerifiedPrincipleQuote | null {
  if (step.verified !== true) return null;
  const quote = step.quote.trim();
  if (!quote) return null;
  return { quote, page: step.page };
}

export function classifyPrincipleError(error: unknown): PrincipleErrorKind {
  if (error instanceof ApiError) {
    if (error.code === "principle_busy") {
      return { kind: "principle_busy" };
    }
    if (error.code === "budget_exceeded") {
      return error.task === "principle"
        ? { kind: "principle_budget_exceeded" }
        : { kind: "budget_exceeded" };
    }
    return { kind: "api_error", message: error.message };
  }
  if (error instanceof Error) {
    return { kind: "api_error", message: error.message };
  }
  return { kind: "unknown" };
}

export interface ConfirmPrincipleDeps {
  fetchView: (paperId: string) => Promise<PrincipleView>;
  postGenerate: (paperId: string, body: { plan_hash: string; mode: PrincipleMode }) => Promise<PrincipleView>;
  requireModel: (task: string, resume: () => void) => void;
  onComplete: (view: PrincipleView) => void;
  onError: (error: unknown) => void;
  isStale?: () => boolean;
}

/** 确认生成原理图解；若触发 409 model_configuration_required，自动配置后重新拉取最新 plan_hash 再提交。 */
export async function confirmPrincipleWithSetup(
  deps: ConfirmPrincipleDeps,
  paperId: string,
  mode: PrincipleMode,
  planHash: string,
  allowReconfigure = true,
): Promise<void> {
  try {
    const view = await deps.postGenerate(paperId, { plan_hash: planHash, mode });
    if (deps.isStale?.()) return;
    deps.onComplete(view);
  } catch (error) {
    if (deps.isStale?.()) return;
    const missingTask = missingModel(error);
    if (missingTask !== null && allowReconfigure) {
      deps.requireModel(missingTask || "principle", () => {
        if (deps.isStale?.()) return;
        void (async () => {
          try {
            const latest = await deps.fetchView(paperId);
            if (deps.isStale?.()) return;
            await confirmPrincipleWithSetup(deps, paperId, mode, latest.plan_hash, false);
          } catch (retryError) {
            if (!deps.isStale?.()) deps.onError(retryError);
          }
        })();
      });
      return;
    }
    deps.onError(error);
  }
}
