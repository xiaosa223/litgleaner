// 动效用到的纯计算。交互模式参照 cult-ui 的 direction-aware-tabs 和 rolling-number（MIT，见 THIRD_PARTY.md），
// 没有引入它依赖的 motion 库：指示条和进出场用 CSS，这里只算方向和数字。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

/** 标签切换时内容滑入的方向：1 从右边进（切到后面的标签），-1 从左边进，0 不滑。 */
export function slideDirection(order: readonly string[], from: string | null, to: string | null): -1 | 0 | 1 {
  const a = from === null ? -1 : order.indexOf(from);
  const b = to === null ? -1 : order.indexOf(to);
  if (a < 0 || b < 0 || a === b) return 0;
  return b > a ? 1 : -1;
}

/** 数字从 from 滚到 to，progress 取 0 到 1，先快后慢；起点和终点精确，中途取整。 */
export function rollValue(from: number, to: number, progress: number): number {
  const t = Math.min(1, Math.max(0, progress));
  if (t === 1) return to;
  const eased = 1 - (1 - t) ** 3;
  return Math.round(from + (to - from) * eased);
}

/** 等待图标的帧，参照 Claude Code 等待时的星形图标：从小到大再回到小。 */
export const WAIT_FRAMES = ["·", "✢", "✳", "✶", "✻", "✽"] as const;

/** 第 tick 帧显示的图标，两端不重复。 */
export function waitFrame(tick: number): string {
  const n = WAIT_FRAMES.length;
  const period = 2 * n - 2;
  const i = Math.max(0, Math.floor(tick)) % period;
  return WAIT_FRAMES[i < n ? i : period - i];
}

/** 已等待多久；不到 3 秒返回 null，短操作不显示用时。 */
export function elapsedLabel(ms: number, ui: UILanguage = getUILanguage()): string | null {
  const s = Math.floor(ms / 1000);
  if (s < 3) return null;
  const c = MESSAGES[ui].common;
  return s < 60
    ? formatMessage(c.elapsedSeconds, { s })
    : formatMessage(c.elapsedMinutesSeconds, { m: Math.floor(s / 60), s: s % 60 });
}
