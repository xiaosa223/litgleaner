// 等待指示：参照 Claude Code 等待时的样子，星形图标循环变化、文字上有一道光扫过、等久了显示用时。
// 所有需要用户等待的地方都用它，不留一行静止的“正在…”。样式在 motion.css。
import { useEffect, useState, type ReactNode } from "react";
import { useI18n } from "./i18n";
import { elapsedLabel, waitFrame } from "./motion";

const FRAME_MS = 120;

function reducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** 从挂载起算的帧序号和已等待毫秒数；减少动态效果时图标不变，只每秒更新用时。 */
function useWaitClock(): { tick: number; ms: number } {
  const [start] = useState(() => Date.now());
  const [now, setNow] = useState(start);
  const [still] = useState(reducedMotion);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), still ? 1000 : FRAME_MS);
    return () => clearInterval(timer);
  }, [still]);
  const ms = now - start;
  return { tick: still ? 4 : Math.floor(ms / FRAME_MS), ms };
}

/**
 * 等待中的一行提示。
 * - 默认是一段文字，带 role="status"，读屏会念出来；
 * - inButton：放在按钮里，不加 role、不加扫光（按钮自身颜色），图标跟随文字颜色；
 * - noRole：外层已经是 role="status" 的区域时用，避免读屏念两遍；
 * - block：独占一块居中显示，用于整页或整块区域在加载；
 * - timer=false：不显示用时（等待时长本身没有意义，或已有进度数字）。
 */
export function Wait({ children, inButton = false, noRole = false, block = false, timer = true }: {
  children: ReactNode; inButton?: boolean; noRole?: boolean; block?: boolean; timer?: boolean;
}) {
  const { ui } = useI18n();
  const { tick, ms } = useWaitClock();
  const elapsed = timer ? elapsedLabel(ms, ui) : null;
  const cls = ["wait", inButton ? "wait-btn" : "", block ? "wait-block" : ""].filter(Boolean).join(" ");
  return (
    <span className={cls} role={inButton || noRole ? undefined : "status"}>
      <span className="wait-glyph" aria-hidden>{waitFrame(tick)}</span>
      <span className="wait-text">{children}</span>
      {elapsed && <span className="wait-time">{elapsed}</span>}
    </span>
  );
}
