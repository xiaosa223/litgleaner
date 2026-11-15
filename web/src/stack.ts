// 双语对照的译文栏：每段译文尽量和原文段落同高，重叠时依次下移。
// 译文栏按页排，超出页底就会和下一页的译文栏叠在一起，所以先往下推、再从页底往上提。

export interface Stacked {
  tops: number[];
  fits: boolean; // 全部译文能放进 [start, limit]；放不下时 tops 按顺序排开
}

/** wants：各段希望的顶边（原文段落的高度）；start：可用区域顶边（让开按钮）；limit：页底。 */
export function stackBlocks(wants: number[], heights: number[], start: number, limit: number, gap: number): Stacked {
  let bottom = start - gap;
  const down = wants.map((want, i) => {
    const top = Math.max(want, bottom + gap);
    bottom = top + heights[i];
    return top;
  });
  if (bottom <= limit) return { tops: down, fits: true };
  const up = [...down];
  let ceiling = limit + gap;
  for (let i = up.length - 1; i >= 0; i--) {
    up[i] = Math.min(up[i], ceiling - gap - heights[i]);
    ceiling = up[i];
  }
  return up.length > 0 && up[0] < start ? { tops: down, fits: false } : { tops: up, fits: true };
}
