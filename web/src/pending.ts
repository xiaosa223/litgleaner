// 用户发起、要等一阵的请求（如调研前的来源检索）：结果存在页面组件之外，离开页面再回来还在，不会被当成取消。
import { useSyncExternalStore } from "react";
import { getUILanguage, MESSAGES } from "./i18n/helpers.ts";

export type Pending<T> =
  | { state: "running" }
  | { state: "done"; value: T }
  | { state: "failed"; message: string };

const entries = new Map<string, Pending<unknown>>();
const listeners = new Set<() => void>();

function set(key: string, entry: Pending<unknown> | null): void {
  if (entry === null) entries.delete(key);
  else entries.set(key, entry);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 同一个 key 已在进行时不重复发起。 */
export function runPending<T>(key: string, task: () => Promise<T>): void {
  if (entries.get(key)?.state === "running") return;
  set(key, { state: "running" });
  task().then(
    (value) => set(key, { state: "done", value }),
    (cause: unknown) => set(key, { state: "failed", message: cause instanceof Error ? cause.message : MESSAGES[getUILanguage()].common.requestFailed }),
  );
}

export function readPending<T>(key: string): Pending<T> | null {
  return (entries.get(key) as Pending<T> | undefined) ?? null;
}

/** 用完结果或放弃时清掉，下次从头开始。 */
export function clearPending(key: string): void {
  if (entries.get(key)?.state !== "running") set(key, null);
}

export function usePending<T>(key: string): Pending<T> | null {
  return useSyncExternalStore(subscribe, () => readPending<T>(key));
}
