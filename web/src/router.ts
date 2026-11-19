import { useSyncExternalStore } from "react";
import { parseRoute, paths, type Route } from "./routes";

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

export function navigate(path: string): void {
  window.dispatchEvent(new Event("workspace-leave"));
  window.history.pushState({ app: true, entry: crypto.randomUUID() }, "", path);
  changed();
}

export function goBack(fallback: string): void {
  if (window.history.state?.app) window.history.back();
  else {
    window.history.replaceState(null, "", fallback);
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

export function updateQuery(values: Record<string, string | null>): void {
  const url = new URL(location.href);
  for (const [name, value] of Object.entries(values)) {
    if (value === null || value === "") url.searchParams.delete(name);
    else url.searchParams.set(name, value);
  }
  history.replaceState(history.state, "", url);
  changed();
}

export function useQueryField<T extends string>(name: string, fallback: T, options?: readonly T[]): [T, (value: T) => void] {
  const raw = useSyncExternalStore(subscribe, () => new URLSearchParams(location.search).get(name));
  const value = raw !== null && (!options || options.includes(raw as T)) ? raw as T : fallback;
  return [value, next => updateQuery({ [name]: next === fallback ? null : next })];
}
