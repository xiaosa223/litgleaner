import type { DimensionSpec } from "./rubricForm";

function topAnchor(dim: DimensionSpec, levelsMax: number): string {
  const keys = Object.keys(dim.anchors).map(Number).filter(Number.isFinite).sort((a, b) => b - a);
  const best = keys.find(key => key <= levelsMax);
  return best === undefined ? dim.label + "强" : dim.anchors[String(best)];
}

export function weightHint(dim: DimensionSpec, levelsMax: number): string {
  return `调高：“${topAnchor(dim, levelsMax)}”的论文排得更靠前，其余各项按比例让出；调低：这一项对排名的影响变小。`;
}

export function gateHint(level: number | null): string {
  return level === null
    ? "不设门槛时，这一项只影响排序。"
    : `这一项低于 ${level} 分的论文不进推荐等级，总分再高也不行。门槛越高，挡掉的越多。`;
}

export function tierHint(label: string): string {
  return `调高：进入“${label}”的论文更少、更精；调低：更多论文进入这一档。`;
}

export function provisionalHint(): string {
  return "论文还没取到全文、只能按摘要打分时，达到这条线先归为“需要全文”提醒你补 PDF。调高：只提醒最有希望的；调低：少漏掉可能重要的论文。";
}
