import type { EdgePatch, LayoutItem, NodePatch } from "./types";

export type Command =
  | { kind: "node-restore"; id: string }
  | { kind: "node-delete"; id: string }
  | { kind: "node-patch"; id: string; before: NodePatch; after: NodePatch }
  | { kind: "layout"; before: LayoutItem[]; after: LayoutItem[] }
  | { kind: "edge-restore"; id: string }
  | { kind: "edge-delete"; id: string }
  | { kind: "edge-patch"; id: string; before: EdgePatch; after: EdgePatch }
  | { kind: "batch"; steps: Command[] };

export function inverse(command: Command): Command {
  switch (command.kind) {
    case "node-restore": return { kind: "node-delete", id: command.id };
    case "node-delete": return { kind: "node-restore", id: command.id };
    case "edge-restore": return { kind: "edge-delete", id: command.id };
    case "edge-delete": return { kind: "edge-restore", id: command.id };
    case "node-patch": return { kind: "node-patch", id: command.id, before: command.after, after: command.before };
    case "edge-patch": return { kind: "edge-patch", id: command.id, before: command.after, after: command.before };
    case "layout": return { kind: "layout", before: command.after, after: command.before };
    case "batch": return { kind: "batch", steps: command.steps.map(inverse).reverse() };
  }
}


export interface History {
  done: Command[];
  undone: Command[];
}

export const emptyHistory: History = { done: [], undone: [] };
const LIMIT = 200;

export function record(history: History, command: Command): History {
  return { done: [...history.done, command].slice(-LIMIT), undone: [] };
}

export function stepBack(history: History): { history: History; run: Command } | null {
  const last = history.done.at(-1);
  if (!last) return null;
  return { history: { done: history.done.slice(0, -1), undone: [...history.undone, last] }, run: inverse(last) };
}

export function stepForward(history: History): { history: History; run: Command } | null {
  const next = history.undone.at(-1);
  if (!next) return null;
  return { history: { done: [...history.done, next], undone: history.undone.slice(0, -1) }, run: next };
}

export function diffPatch<T extends object>(current: T, next: Partial<T>): { before: Partial<T>; after: Partial<T> } | null {
  const before: Partial<T> = {};
  const after: Partial<T> = {};
  for (const key of Object.keys(next) as (keyof T)[]) {
    if (next[key] === undefined || next[key] === current[key]) continue;
    before[key] = current[key];
    after[key] = next[key];
  }
  return Object.keys(after).length ? { before, after } : null;
}
