import type { Block } from "./types";

export function nextBlock(blocks: Block[], current: number, step: 1 | -1): Block | null {
  const stops = blocks.filter((b) => b.translatable && b.bbox !== null);
  const at = stops.findIndex((b) => b.index === current);
  return stops[at + step] ?? null;
}
