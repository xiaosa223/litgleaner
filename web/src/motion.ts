// 动效用到的纯计算。交互模式参照 cult-ui 的 direction-aware-tabs 和 rolling-number（MIT，见 THIRD_PARTY.md），
// 没有引入它依赖的 motion 库：指示条和进出场用 CSS，这里只算方向和数字。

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
