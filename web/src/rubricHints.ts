import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import type { DimensionSpec } from "./rubricForm.ts";

function topAnchor(dim: DimensionSpec, levelsMax: number, ui: UILanguage): string {
  const keys = Object.keys(dim.anchors).map(Number).filter(Number.isFinite).sort((a, b) => b - a);
  const best = keys.find(key => key <= levelsMax);
  return best === undefined
    ? formatMessage(MESSAGES[ui].topicRubric.dimStrongFallback, { label: dim.label })
    : dim.anchors[String(best)];
}

export function weightHint(dim: DimensionSpec, levelsMax: number, ui: UILanguage = getUILanguage()): string {
  return formatMessage(MESSAGES[ui].topicRubric.weightHint, { anchor: topAnchor(dim, levelsMax, ui) });
}

export function gateHint(level: number | null, ui: UILanguage = getUILanguage()): string {
  const r = MESSAGES[ui].topicRubric;
  return level === null ? r.gateHintNone : formatMessage(r.gateHintLevel, { level });
}

export function tierHint(label: string, ui: UILanguage = getUILanguage()): string {
  return formatMessage(MESSAGES[ui].topicRubric.tierHint, { label });
}

export function provisionalHint(ui: UILanguage = getUILanguage()): string {
  return MESSAGES[ui].topicRubric.provisionalHint;
}
