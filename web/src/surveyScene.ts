import type { Attention, FulltextCount, PaperProgress } from "./surveyPapers.ts";

export interface StageProgress { name: string; done: number; pending: number; dead: number; workers?: number }

export interface SurveyProgress {
  iteration: number; rounds: number; candidates: number; collected: boolean; stages: StageProgress[];
  papers?: PaperProgress[]; fulltext?: FulltextCount[]; attention?: Attention[];
}

export const SURVEY_STEP_COUNT = 8;

export function activeSurveyStepIndex(progress: SurveyProgress): number {
  if (!progress.collected) return 0;
  const stages = progress.stages;
  const pending = stages.findIndex((s) => s.pending > 0);
  if (pending >= 0) return pending + 1;
  let last = -1;
  stages.forEach((s, i) => { if (s.done + s.dead > 0) last = i; });
  return last + 2;
}

function activeBoundedStep(progress: SurveyProgress): number {
  const active = activeSurveyStepIndex(progress);
  return active >= 0 && active < SURVEY_STEP_COUNT ? active : -1;
}

export const GATES = 6;
export const COLUMNS = GATES + 2;
export const DEFAULT_LANES = 4;
const LANE_CAP = 8;
const LEVEL_CAP = 26;
const MODEL_STAGES = new Set(["triage", "extract", "assess"]);

export const CHAIN = 1 + GATES * 3;
export const PILES = CHAIN + GATES;
export const pile = {
  source: 0,
  queue: (gate: number) => 1 + gate * 3,
  gate: (gate: number) => 2 + gate * 3,
  done: (gate: number) => 3 + gate * 3,
  dead: (gate: number) => CHAIN + gate,
};

export interface StageScene {
  round: number;
  lanes: number;
  papersPerCard: number;
  cards: number[];
  leftBehind: boolean[];
  passedGates: number;
  activeGate: number | null;
  modelAtWork: boolean;
  inflow: boolean;
}

const emptyScene = (inflow: boolean): StageScene => ({
  round: 0, lanes: DEFAULT_LANES, papersPerCard: 1, cards: new Array<number>(PILES).fill(0),
  leftBehind: new Array<boolean>(PILES).fill(false), passedGates: 0, activeGate: null, modelAtWork: false, inflow,
});

const scale = (papers: number[], peak: number, lanes: number): { papersPerCard: number; cards: number[] } => {
  const papersPerCard = Math.max(1, Math.ceil(peak / (LEVEL_CAP * lanes)));
  return { papersPerCard, cards: papers.map((n) => (n === 0 ? 0 : Math.max(1, Math.round(n / papersPerCard)))) };
};

export const searchingScene = (): StageScene => emptyScene(true);

export const queuedScene = (): StageScene => emptyScene(false);

export function previewedScene(candidates: number): StageScene {
  const base = emptyScene(false);
  const papers = base.cards.map((_, index) => (index === pile.source ? candidates : 0));
  return { ...base, ...scale(papers, candidates, base.lanes) };
}

export function stageScene(progress: SurveyProgress): StageScene {
  const stages = progress.stages.slice(0, GATES);
  const total = stages.map((s) => s.done + s.pending + s.dead);
  const lanes = Math.min(LANE_CAP, Math.max(1, ...stages.map((s) => s.workers ?? 1)));
  const papers = new Array<number>(PILES).fill(0);
  const leftBehind = new Array<boolean>(PILES).fill(false);
  papers[pile.source] = progress.collected ? Math.max(0, progress.candidates - (total[0] ?? 0)) : progress.candidates;
  leftBehind[pile.source] = progress.collected && total.some((n) => n > 0);
  stages.forEach((stage, gate) => {
    const next = total.findIndex((n, i) => i > gate && n > 0);
    const forwarded = next < 0 ? 0 : Math.min(stage.done, total[next]);
    papers[pile.queue(gate)] = stage.pending;
    papers[pile.done(gate)] = stage.done - forwarded;
    papers[pile.dead(gate)] = stage.dead;
    leftBehind[pile.done(gate)] = next >= 0;
  });
  const scaled = scale(papers, Math.max(progress.candidates, ...papers), lanes);
  const step = activeBoundedStep(progress);
  const activeGate = step >= 1 && step <= stages.length ? step - 1 : null;
  const cards = [...scaled.cards];
  if (activeGate !== null) {
    const busy = Math.min(lanes, stages[activeGate].workers ?? 1, cards[pile.queue(activeGate)]);
    cards[pile.gate(activeGate)] = busy;
    cards[pile.queue(activeGate)] -= busy;
  }
  return {
    round: progress.iteration, lanes, papersPerCard: scaled.papersPerCard, cards, leftBehind,
    passedGates: Math.max(0, Math.min(stages.length, step - 1)),
    activeGate,
    modelAtWork: activeGate !== null && MODEL_STAGES.has(stages[activeGate].name),
    inflow: !progress.collected,
  };
}

export function papersInProgress(progress: SurveyProgress): number {
  const step = activeBoundedStep(progress);
  const stage = step >= 1 ? progress.stages[step - 1] : undefined;
  return stage ? Math.min(stage.workers ?? 1, stage.pending) : 0;
}

export const SPACING = 2;
export const LANE_GAP = 0.8;
export const LEVEL = 0.058;
export const CARD_HEIGHT = 0.044;
export const SETTLED_SQUASH = 0.28;
export const HOVER = 0.4;
const DEAD_OFFSET = 0.75;

export const columnX = (column: number): number => (column - (COLUMNS - 1) / 2) * SPACING;
export const gateX = (gate: number): number => columnX(gate + 1);
export const laneZ = (lane: number, lanes: number): number => (lane - (lanes - 1) / 2) * LANE_GAP;
export const deadZ = (lanes: number): number => laneZ(lanes - 1, lanes) + DEAD_OFFSET;

export const isDeadPile = (index: number): boolean => index >= CHAIN;
export const isGatePile = (index: number): boolean => index > 0 && index < CHAIN && (index - 1) % 3 === 1;

function restX(gatesPassedBefore: number): number {
  if (gatesPassedBefore === 0) return columnX(0);
  if (gatesPassedBefore === GATES) return columnX(COLUMNS - 1);
  return (gateX(gatesPassedBefore - 1) + gateX(gatesPassedBefore)) / 2;
}

export function pileX(index: number): number {
  if (isDeadPile(index)) return gateX(index - CHAIN);
  return isGatePile(index) ? gateX(gatesPassed(index)) : restX(gatesPassed(index));
}

export function pileBeneath(index: number): number | null {
  if (index === pile.source || isDeadPile(index) || (index - 1) % 3 !== 0) return null;
  const gate = (index - 1) / 3;
  return gate === 0 ? pile.source : pile.done(gate - 1);
}

export interface Point { x: number; y: number; z: number }

export function cardSlot(index: number, position: number, lanes: number, laneShift = 0): Point {
  const x = pileX(index);
  if (isDeadPile(index)) return { x, y: (position + 0.5) * LEVEL, z: deadZ(lanes) };
  const z = laneZ((position + laneShift) % lanes, lanes);
  if (isGatePile(index)) return { x, y: HOVER, z };
  return { x, y: (Math.floor(position / lanes) + 0.5) * LEVEL, z };
}

export const pileLevels = (cards: number, lanes: number): number => Math.ceil(Math.max(0, cards) / lanes);

export interface CardForm { width: number; depth: number; ink: number; accent: number }

const FORM_AFTER_GATES: CardForm[] = [
  { width: 0.4, depth: 0.34, ink: 0.24, accent: 0 },
  { width: 0.4, depth: 0.34, ink: 0.5, accent: 0 },
  { width: 0.54, depth: 0.46, ink: 0.5, accent: 0 },
  { width: 0.54, depth: 0.46, ink: 0.34, accent: 0.3 },
  { width: 0.42, depth: 0.36, ink: 0, accent: 0.6 },
  { width: 0.42, depth: 0.36, ink: 0, accent: 0.82 },
  { width: 0.42, depth: 0.36, ink: 0, accent: 1 },
];
export const LEFT_BEHIND_INK = 0.1;

export function gatesPassed(index: number): number {
  if (index === pile.source) return 0;
  if (isDeadPile(index)) return index - CHAIN;
  const gate = Math.floor((index - 1) / 3);
  return (index - 1) % 3 === 2 ? gate + 1 : gate;
}

export const pileForm = (index: number): CardForm => FORM_AFTER_GATES[gatesPassed(index)];
