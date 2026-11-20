export const BATCH_LIMIT = 20;
export const BATCH_GAP_MS = 5_000;
const PAUSING = new Set(["sign-in", "site-access"]);

export type BatchPaper = { id: string; doi: string | null; has_pdf: boolean; title: string };
export type BatchFailure = { id: string; title: string; reason: string };
export type BatchPhase = "idle" | "running" | "paused" | "cooldown" | "finished" | "cancelled";
export type BatchState = {
  queue: BatchPaper[];
  index: number;
  phase: BatchPhase;
  succeeded: string[];
  failed: BatchFailure[];
  finishedAt: number | null;
  overflow: number;
};
export type BatchEvent =
  | { type: "start"; at: number }
  | { type: "next"; at: number }
  | { type: "attached"; at: number }
  | { type: "failed"; reason: string; at: number }
  | { type: "attention"; reason: string; at: number }
  | { type: "resumed" }
  | { type: "cancel" };

export function planBatch(papers: readonly BatchPaper[]): BatchState {
  const seen = new Set<string>();
  const eligible = papers.filter((paper) => {
    const key = paper.doi?.trim().toLowerCase();
    if (!key || paper.has_pdf || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return {
    queue: eligible.slice(0, BATCH_LIMIT), index: 0, phase: "idle", succeeded: [], failed: [],
    finishedAt: null, overflow: Math.max(0, eligible.length - BATCH_LIMIT),
  };
}

export function current(state: BatchState): BatchPaper | null {
  return state.phase === "running" || state.phase === "paused" ? state.queue[state.index] ?? null : null;
}

export function waitBeforeNext(state: BatchState, now: number): number {
  return state.finishedAt === null ? 0 : Math.max(0, BATCH_GAP_MS - (now - state.finishedAt));
}

function settle(state: BatchState, at: number, outcome: { ok: true } | { ok: false; reason: string }): BatchState {
  const paper = state.queue[state.index];
  const succeeded = outcome.ok ? [...state.succeeded, paper.id] : state.succeeded;
  const failed = outcome.ok ? state.failed : [...state.failed, { id: paper.id, title: paper.title, reason: outcome.reason }];
  const last = state.index + 1 >= state.queue.length;
  return { ...state, succeeded, failed, finishedAt: at, phase: last ? "finished" : "cooldown", index: last ? state.index : state.index + 1 };
}

export function batchReducer(state: BatchState, event: BatchEvent): BatchState {
  const active = state.phase === "running" || state.phase === "paused";
  switch (event.type) {
    case "start":
      return state.phase === "idle" && state.queue.length ? { ...state, phase: "running" } : state;
    case "next":
      return state.phase === "cooldown" ? { ...state, phase: "running" } : state;
    case "attached":
      return active ? settle(state, event.at, { ok: true }) : state;
    case "failed":
      return active ? settle(state, event.at, { ok: false, reason: event.reason }) : state;
    case "attention":
      if (!active) return state;
      return PAUSING.has(event.reason) ? { ...state, phase: "paused" } : settle(state, event.at, { ok: false, reason: event.reason });
    case "resumed":
      return state.phase === "paused" ? { ...state, phase: "running" } : state;
    case "cancel":
      return state.phase === "finished" ? state : { ...state, phase: "cancelled" };
  }
}
