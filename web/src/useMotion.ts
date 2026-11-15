// 动效的三个 hook：滑动指示条、标签内容按方向滑入、数字滚动。样式在 motion.css。
// 系统设置了“减少动态效果”时，后两个直接跳到终态，指示条的过渡由 CSS 关掉。
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefCallback, type RefObject } from "react";
import { rollValue, slideDirection } from "./motion";

const ACTIVE = ':scope > [aria-selected="true"], :scope > [aria-pressed="true"]';
const EASE = "cubic-bezier(.22, 1, .36, 1)";

function reducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function measure(box: HTMLElement): void {
  const active = box.querySelector<HTMLElement>(ACTIVE);
  if (!active || active.offsetWidth === 0) {
    box.dataset.ind = "none";
    return;
  }
  box.style.setProperty("--ind-x", `${active.offsetLeft}px`);
  box.style.setProperty("--ind-w", `${active.offsetWidth}px`);
  box.dataset.ind = "on";
}

/**
 * 给一组标签或分段按钮加滑动指示条：量出当前选中项的位置写进 CSS 变量，由容器的 ::after 画出来并过渡。
 * 每次渲染后重新量（选中项、文字、按钮个数都可能变），容器尺寸变化时也重新量。
 * 返回回调 ref：容器可能晚于组件挂载才出现（先显示“正在加载”），出现时才开始观察。
 */
export function useIndicator<T extends HTMLElement>(): RefCallback<T> {
  const node = useRef<T | null>(null);
  useLayoutEffect(() => {
    if (node.current) measure(node.current);
  });
  return useCallback((box: T) => {
    node.current = box;
    measure(box);
    // 第一次定位不过渡，之后才滑动
    const frame = requestAnimationFrame(() => { box.dataset.indAnim = ""; });
    const observer = new ResizeObserver(() => measure(box));
    observer.observe(box);
    return () => {
      node.current = null;
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, []);
}

/** 标签内容的容器：切换标签时按前后方向轻轻滑入。不重新挂载内容，没保存的修改不受影响。 */
export function usePaneSlide<T extends HTMLElement>(order: readonly string[], current: string | null): RefObject<T | null> {
  const ref = useRef<T | null>(null);
  const previous = useRef(current);
  const running = useRef<Animation | null>(null);
  useLayoutEffect(() => {
    const direction = slideDirection(order, previous.current, current);
    previous.current = current;
    if (direction === 0 || !ref.current || reducedMotion()) return;
    running.current?.cancel(); // 连续切换时只保留最后一次
    running.current = ref.current.animate(
      [{ opacity: 0, transform: `translateX(${direction * 14}px)` }, { opacity: 1, transform: "none" }],
      { duration: 240, easing: EASE },
    );
    // order 每次渲染都是新数组，只在当前标签变化时触发
  }, [current]);
  return ref;
}

/** 数值变化时滚动到新值；首次显示不滚动，直接给出真实数字。 */
export function useRolling(value: number, duration = 500): number {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    if (start === value) return;
    if (reducedMotion()) {
      from.current = value;
      setShown(value);
      return;
    }
    let frame = 0;
    const began = performance.now();
    const step = (now: number) => {
      const next = rollValue(start, value, (now - began) / duration);
      from.current = next;
      setShown(next);
      if (next !== value) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);
  return shown;
}
