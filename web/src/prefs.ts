// 读者的偏好和进行中任务的编号，存在服务里（ADR 0037）：首屏前读一次全部放进内存，之后同步读取；
// 修改立即生效并写回服务。同一个偏好在多个组件里使用时保持同步（设置页改了，其他页面立即生效）。
import { useCallback, useSyncExternalStore } from "react";
import { api } from "./api";
import { getUILanguage, MESSAGES } from "./i18n/helpers.ts";

const cache = new Map<string, unknown>();
const listeners = new Set<() => void>();
const failures = new Set<(message: string) => void>();

function notify(): void {
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 首屏渲染前调用一次；读不到时用各处的默认值照常渲染。 */
export async function loadPrefs(): Promise<void> {
  try {
    const all = await api.preferences();
    cache.clear();
    Object.entries(all).forEach(([key, value]) => cache.set(key, value));
    notify();
  } catch {
    cache.clear();
  }
}

export function readPref<T>(key: string, fallback: T): T {
  return cache.has(key) ? (cache.get(key) as T) : fallback;
}

/** 写入偏好；null 表示删除。写回失败时通知订阅者，内存里的新值本次照常生效。 */
export function writePref(key: string, value: unknown): void {
  if (value === null) cache.delete(key);
  else cache.set(key, value);
  notify();
  const saved = value === null ? api.deletePreference(key) : api.setPreference(key, value);
  saved.catch((cause: unknown) => {
    const message = cause instanceof Error ? cause.message : MESSAGES[getUILanguage()].common.prefsLocalFallback;
    failures.forEach((listener) => listener(message));
  });
}

/** 写回失败时调用 listener，用来提示一次。 */
export function onPrefsWriteFailure(listener: (message: string) => void): () => void {
  failures.add(listener);
  return () => failures.delete(listener);
}

/** 课题上进行中任务的编号：离开页面、重启应用后回来还能接着显示进度。 */
export type TopicTask = "survey-run" | "map-job" | "draft-job";

export const savedTask = (kind: TopicTask, topicId: string): string | null => readPref<string | null>(`${kind}:${topicId}`, null);

export const saveTask = (kind: TopicTask, topicId: string, id: string | null): void => writePref(`${kind}:${topicId}`, id);

export function usePref<T>(key: string, fallback: T): [T, (value: T) => void] {
  const value = useSyncExternalStore(subscribe, () => readPref(key, fallback));
  const update = useCallback((next: T) => writePref(key, next), [key]);
  return [value, update];
}

/** 窗口是否满足媒体查询，随窗口变化更新。 */
export function useMedia(query: string): boolean {
  const subscribeMedia = useCallback(
    (listener: () => void) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", listener);
      return () => media.removeEventListener("change", listener);
    },
    [query],
  );
  return useSyncExternalStore(subscribeMedia, () => window.matchMedia(query).matches);
}

/** 翻译的显示方式：原文、原版并排、全文覆盖（译文盖在原文位置上）、段落双栏对照。 */
export type TranslateMode = "off" | "parallel" | "overlay" | "column";

export function useTranslateMode(): [TranslateMode, (mode: TranslateMode) => void] {
  const [mode, setMode] = usePref<TranslateMode>("translate-mode", "off");
  return [mode, setMode];
}
