import { useLayoutEffect, useRef } from "react";
import { useEntry } from "./router";

interface ScreenPosition { top: number; anchor?: string; offset?: number }

export function useScreenPosition() {
  const ref = useRef<HTMLElement>(null);
  const entry = useEntry();
  useLayoutEffect(() => {
    const screen = ref.current;
    if (!screen) return;
    const saved: ScreenPosition | undefined = history.state?.screen;
    let restoring = Boolean(saved);
    let scrollTimer: number | undefined;
    let clicked: HTMLElement | null = null;
    const offsetOf = (row: Element) => row.getBoundingClientRect().top - screen.getBoundingClientRect().top;
    const save = () => {
      if (restoring || String(history.state?.entry ?? location.pathname) !== entry) return;
      const focused = document.activeElement?.closest<HTMLElement>("[data-workspace-anchor]");
      const anchor = clicked ?? focused;
      const row = anchor && screen.contains(anchor) ? anchor : null;
      const next: ScreenPosition = { top: screen.scrollTop };
      if (row) { next.anchor = row.dataset.workspaceAnchor; next.offset = offsetOf(row); }
      history.replaceState({ ...history.state, screen: next }, "");
    };
    const onScroll = () => {
      if (restoring) return;
      window.clearTimeout(scrollTimer);
      scrollTimer = window.setTimeout(save, 250);
    };
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Element) clicked = event.target.closest("[data-workspace-anchor]");
    };
    const observer = new MutationObserver(() => restore());
    function stop() {
      restoring = false;
      observer.disconnect();
    }
    function restore() {
      if (!screen || !saved || !restoring) return;
      const row = saved.anchor ? screen.querySelector('[data-workspace-anchor="' + CSS.escape(saved.anchor) + '"]') : null;
      const target = row ? screen.scrollTop + offsetOf(row) - (saved.offset ?? 0) : saved.top;
      screen.scrollTop = target;
      if ((!saved.anchor || row) && Math.abs(screen.scrollTop - target) < 2) stop();
    }
    if (saved) {
      observer.observe(screen, { childList: true, subtree: true });
      restore();
    } else screen.scrollTop = 0;
    screen.addEventListener("wheel", stop, { passive: true });
    screen.addEventListener("touchstart", stop, { passive: true });
    screen.addEventListener("pointerdown", stop);
    screen.addEventListener("click", onClick, true);
    screen.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("workspace-leave", save);
    window.addEventListener("pagehide", save);
    return () => {
      window.clearTimeout(scrollTimer);
      observer.disconnect();
      screen.removeEventListener("wheel", stop);
      screen.removeEventListener("touchstart", stop);
      screen.removeEventListener("pointerdown", stop);
      screen.removeEventListener("click", onClick, true);
      screen.removeEventListener("scroll", onScroll);
      window.removeEventListener("workspace-leave", save);
      window.removeEventListener("pagehide", save);
    };
  }, [entry]);
  return ref;
}
