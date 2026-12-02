import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "../i18n/helpers.ts";

export type LivePhase = "retrieving" | "sending" | "generating" | "verifying";

export type LiveEvent =
  | { type: "phase"; phase: LivePhase }
  | { type: "draft"; statements: string[] }
  | { type: "final" }
  | { type: "error"; message: string }
  | { type: "not_live" };

export interface LiveState {
  phase: LivePhase | null;
  draft: string[];
  ended: "final" | "error" | "not_live" | null;
  error: string | null;
}

export const idleLive: LiveState = { phase: null, draft: [], ended: null, error: null };

export function applyLive(state: LiveState, event: LiveEvent): LiveState {
  switch (event.type) {
    case "phase": return { ...state, phase: event.phase };
    case "draft": return { ...state, draft: event.statements };
    case "final": return { ...state, draft: [], ended: "final" };
    case "error": return { ...state, draft: [], ended: "error", error: event.message };
    case "not_live": return { ...state, ended: "not_live" };
  }
}

export function phaseText(
  phase: LivePhase | null,
  answerer: string | null,
  ui: UILanguage = getUILanguage(),
): string {
  const live = MESSAGES[ui].chat.live;
  const who = answerer ?? live.defaultAnswerer;
  switch (phase) {
    case "retrieving": return live.retrieving;
    case "sending": return formatMessage(live.sending, { who });
    case "generating": return formatMessage(live.generating, { who });
    case "verifying": return live.verifying;
    case null: return live.queued;
  }
}

const PHASES = new Set<string>(["retrieving", "sending", "generating", "verifying"]);

export function parseLive(
  kind: string,
  data: string | undefined,
  ui: UILanguage = getUILanguage(),
): LiveEvent | null {
  if (data === undefined) return null;
  let body: Record<string, unknown>;
  try { body = JSON.parse(data) as Record<string, unknown>; } catch { return null; }
  const text = (key: string) => (typeof body[key] === "string" ? (body[key] as string) : "");
  switch (kind) {
    case "phase": return PHASES.has(text("phase")) ? { type: "phase", phase: text("phase") as LivePhase } : null;
    case "draft": return { type: "draft", statements: text("text").split(/\n{2,}/).map((s) => s.trim()).filter(Boolean) };
    case "final": return { type: "final" };
    case "error": return { type: "error", message: text("message") || MESSAGES[ui].chat.live.errorFallback };
    case "not_live": return { type: "not_live" };
    default: return null;
  }
}
