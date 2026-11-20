import { useSyncExternalStore } from "react";
import { backTarget, parseRoute, paths, withQuery, type Route } from "./routes";

export { paths, type Route };

function subscribe(callback: () => void) {
  window.addEventListener("popstate", callback);
  window.addEventListener("hashchange", callback);
  return () => {
    window.removeEventListener("popstate", callback);
    window.removeEventListener("hashchange", callback);
  };
}

function changed() {
  window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
}

function push(path: string): void {
  window.dispatchEvent(new Event("workspace-leave"));
  window.history.pushState({ app: true, entry: crypto.randomUUID() }, "", path);
  changed();
}

export function navigate(path: string): void {
  push(path);
}

export function goBack(fallback: string): void {
  if (window.history.state?.app) window.history.back();
  else {
    window.history.replaceState(null, "", backTarget(document.referrer, location.origin, location.pathname, fallback));
    changed();
  }
}

export function useRoute(): Route {
  return parseRoute(useSyncExternalStore(subscribe, () => location.pathname));
}

export function useLocationHash(): string {
  return useSyncExternalStore(subscribe, () => location.hash.slice(1));
}

export function useEntry(): string {
  return useSyncExternalStore(subscribe, () => String(history.state?.entry ?? location.pathname));
}

export type HistoryMode = "replace" | "push";

/** 切换页签、筛选项、打开详情这类“换一级”的操作用 push，能被“返回”退回；输入框和分页用 replace。 */
export function updateQuery(values: Record<string, string | null>, mode: HistoryMode = "replace"): void {
  const next = withQuery(location.href, values);
  if (next === location.pathname + location.search + location.hash) return;
  if (mode === "push") push(next);
  else {
    history.replaceState(history.state, "", next);
    changed();
  }
}

export function useQueryField<T extends string>(
  name: string, fallback: T, options?: readonly T[], mode: HistoryMode = "replace",
): [T, (value: T) => void] {
  const raw = useSyncExternalStore(subscribe, () => new URLSearchParams(location.search).get(name));
  const value = raw !== null && (!options || options.includes(raw as T)) ? raw as T : fallback;
  return [value, next => updateQuery({ [name]: next === fallback ? null : next }, mode)];
}
