import {
  CARD_HEIGHT, CHAIN, GATES, LEFT_BEHIND_INK, LEVEL, PILES, SETTLED_SQUASH, cardSlot, columnX, isDeadPile, isGatePile, laneZ, pile,
  pileBeneath, pileForm, pileLevels, queuedScene, type CardForm, type Point, type StageScene,
} from "./surveyScene.ts";

export const OUTSIDE = -1;
export interface Flight { from: number; to: number; count: number }

function deadFlights(have: readonly number[], delta: number[]): Flight[] {
  const flights: Flight[] = [];
  for (let gate = 0; gate < GATES; gate++) {
    const dead = pile.dead(gate);
    const change = delta[dead];
    if (change < 0) flights.push({ from: dead, to: OUTSIDE, count: -change });
    if (change <= 0) continue;
    const fromGate = Math.min(change, have[pile.gate(gate)]);
    const sources: [number, number][] = [[pile.gate(gate), fromGate], [pile.queue(gate), change - fromGate]];
    for (const [from, count] of sources) {
      if (count === 0) continue;
      flights.push({ from, to: dead, count });
      delta[from] += count;
    }
  }
  return flights;
}

export function planFlights(have: readonly number[], want: readonly number[]): Flight[] {
  const delta = want.map((n, i) => n - have[i]);
  const flights = deadFlights(have, delta);
  const appear = new Array<number>(CHAIN).fill(0);
  const vanish = new Array<number>(CHAIN).fill(0);
  let surplus = 0;
  for (let i = 0; i < CHAIN; i++) {
    surplus -= delta[i];
    if (surplus < 0) { appear[i] = -surplus; surplus = 0; }
  }
  let need = 0;
  for (let i = CHAIN - 1; i >= 0; i--) {
    need += delta[i];
    if (need < 0) { vanish[i] = -need; need = 0; }
  }
  const crossing: number[] = [];
  let flow = 0;
  for (let i = 0; i < CHAIN; i++) {
    flow -= delta[i] - appear[i] + vanish[i];
    crossing.push(flow);
  }
  let from = 0;
  while (from < CHAIN - 1) {
    if (crossing[from] === 0) { from++; continue; }
    let to = from + 1;
    while (to < CHAIN - 1 && have[to] === 0 && want[to] === 0 && crossing[to] === crossing[from]) to++;
    flights.push({ from, to, count: crossing[from] });
    from = to;
  }
  appear.forEach((count, to) => { if (count > 0) flights.push({ from: OUTSIDE, to, count }); });
  vanish.forEach((count, at) => { if (count > 0) flights.push({ from: at, to: OUTSIDE, count }); });
  return flights;
}

export const CARD_STRIDE = 9;

const BURST_MS = 2400;
const GAP_MIN_MS = 24;
const GAP_MAX_MS = 170;
const UPSTREAM_DELAY_MS = 150;
const FLIGHT_CAP = 96;
const TRAVEL_MS = 560;
const TRAVEL_MS_PER_UNIT = 150;
const HOP = 0.16;
const INFLOW_GAP_MS = 210;
const INFLOW_MS = 1300;
const INFLOW_DROP = 1.5;
const FADE_MS = 500;
const BOB = 0.022;
const BOB_MS = 520;

interface Mover {
  from: number; to: number; start: number; duration: number; begun: boolean; inflow: boolean;
  a: Point; b: Point;
}

const ORIGIN: Point = { x: 0, y: 0, z: 0 };
const zeros = (): number[] => new Array<number>(PILES).fill(0);
const mix = (a: number, b: number, t: number): number => a + (b - a) * t;
const ease = (t: number): number => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

export class StageMotion {
  private scene: StageScene = queuedScene();
  private placed = false;
  private clock = 0;
  private nextInflow = 0;
  private inflowLane = 0;
  private shown = zeros();
  private leaving = zeros();
  private arriving = zeros();
  private airborne = zeros();
  private fade = zeros();
  private laneShift = zeros();
  private movers: Mover[] = [];

  apply(scene: StageScene, instant: boolean): void {
    const restart = instant || !this.placed || scene.round !== this.scene.round || scene.lanes !== this.scene.lanes;
    this.scene = scene;
    this.placed = true;
    if (restart) {
      this.shown = [...scene.cards];
      this.leaving = zeros();
      this.arriving = zeros();
      this.airborne = zeros();
      this.laneShift = zeros();
      this.fade = scene.leftBehind.map(Number);
      this.movers = [];
      return;
    }
    const settled = this.shown.map((n, i) => n - this.leaving[i] + this.arriving[i]);
    const downstreamFirst = planFlights(settled, scene.cards).sort((x, y) => y.from - x.from);
    downstreamFirst.forEach((flight, order) => this.launch(flight, this.clock + order * UPSTREAM_DELAY_MS));
  }

  private launch(flight: Flight, start: number): void {
    const flown = Math.min(flight.count, FLIGHT_CAP);
    const direct = flight.count - flown;
    if (flight.from !== OUTSIDE) this.shown[flight.from] -= direct;
    if (flight.to !== OUTSIDE) this.shown[flight.to] += direct;
    const gap = Math.min(GAP_MAX_MS, Math.max(GAP_MIN_MS, BURST_MS / flown));
    for (let k = 0; k < flown; k++) {
      this.movers.push({ from: flight.from, to: flight.to, start: start + k * gap, duration: TRAVEL_MS, begun: false, inflow: false, a: ORIGIN, b: ORIGIN });
      if (flight.from !== OUTSIDE) this.leaving[flight.from]++;
      if (flight.to !== OUTSIDE) this.arriving[flight.to]++;
    }
  }

  private squash(index: number): number {
    return mix(1, SETTLED_SQUASH, this.fade[index]);
  }

  private place(index: number, position: number): Point {
    const slot = cardSlot(index, position, this.scene.lanes, this.laneShift[index]);
    if (isGatePile(index) || isDeadPile(index)) return slot;
    const beneath = pileBeneath(index);
    const base = beneath === null ? 0 : pileLevels(this.shown[beneath], this.scene.lanes) * LEVEL * this.squash(beneath);
    return { x: slot.x, y: base + slot.y * this.squash(index), z: slot.z };
  }

  private begin(mover: Mover): void {
    const lanes = this.scene.lanes;
    mover.begun = true;
    let a: Point | null = null;
    if (mover.from !== OUTSIDE) {
      this.leaving[mover.from]--;
      this.shown[mover.from]--;
      a = this.place(mover.from, isGatePile(mover.from) ? 0 : Math.max(0, this.shown[mover.from]));
      if (isGatePile(mover.from)) this.laneShift[mover.from] = (this.laneShift[mover.from] + 1) % lanes;
    }
    let b: Point | null = null;
    if (mover.to !== OUTSIDE) {
      b = this.place(mover.to, Math.max(0, this.shown[mover.to] + this.airborne[mover.to]));
      this.airborne[mover.to]++;
    }
    mover.a = a ?? { x: b!.x, y: b!.y + 0.5, z: b!.z };
    mover.b = b ?? { x: mover.a.x, y: Math.max(0, mover.a.y - 0.2), z: mover.a.z };
    mover.duration = TRAVEL_MS + TRAVEL_MS_PER_UNIT * Math.abs(mover.b.x - mover.a.x);
  }

  private land(mover: Mover): void {
    if (mover.to === OUTSIDE) return;
    this.arriving[mover.to]--;
    this.airborne[mover.to]--;
    this.shown[mover.to]++;
  }

  private feedInflow(): void {
    if (!this.scene.inflow || this.clock < this.nextInflow) return;
    this.nextInflow = this.clock + INFLOW_GAP_MS;
    const lanes = this.scene.lanes;
    const lane = this.inflowLane;
    this.inflowLane = (lane + 1) % lanes;
    const top = this.place(pile.source, Math.max(0, this.shown[pile.source])).y;
    const z = laneZ(lane, lanes);
    this.movers.push({
      from: OUTSIDE, to: OUTSIDE, start: this.clock, duration: INFLOW_MS, begun: true, inflow: true,
      a: { x: columnX(0), y: top + INFLOW_DROP, z }, b: { x: columnX(0), y: top, z },
    });
  }

  step(elapsedMs: number): void {
    this.clock += elapsedMs;
    for (const mover of this.movers) if (!mover.begun && this.clock >= mover.start) this.begin(mover);
    this.movers = this.movers.filter((mover) => {
      if (!mover.begun || this.clock < mover.start + mover.duration) return true;
      this.land(mover);
      return false;
    });
    this.feedInflow();
    const rate = Math.min(1, elapsedMs / FADE_MS);
    this.fade = this.fade.map((value, i) => {
      const goal = this.scene.leftBehind[i] ? 1 : 0;
      return Math.abs(goal - value) < 0.01 ? goal : value + (goal - value) * rate;
    });
  }

  get animating(): boolean {
    return this.movers.length > 0 || this.scene.inflow
      || this.scene.cards.some((n, i) => n > 0 && isGatePile(i))
      || this.fade.some((value, i) => value !== (this.scene.leftBehind[i] ? 1 : 0));
  }

  get counts(): readonly number[] {
    return this.shown;
  }

  write(out: Float32Array): number {
    const capacity = Math.floor(out.length / CARD_STRIDE);
    let n = 0;
    const put = (p: Point, form: CardForm, size: number, fade: number, warn: number): void => {
      if (n >= capacity) return;
      out.set([
        p.x, p.y, p.z, form.width * size, CARD_HEIGHT * size * mix(1, SETTLED_SQUASH, fade), form.depth * size,
        mix(form.ink, LEFT_BEHIND_INK, fade), form.accent * (1 - fade), warn,
      ], n * CARD_STRIDE);
      n++;
    };
    for (let index = 0; index < PILES; index++) {
      const form = pileForm(index);
      const hovering = isGatePile(index);
      for (let position = 0; position < this.shown[index]; position++) {
        const slot = this.place(index, position);
        const bob = hovering ? BOB * Math.sin(this.clock / BOB_MS + slot.z * 4) : 0;
        put({ x: slot.x, y: slot.y + bob, z: slot.z }, form, 1, this.fade[index], isDeadPile(index) ? 1 : 0);
      }
    }
    for (const mover of this.movers) {
      if (!mover.begun) continue;
      const t = Math.min(1, Math.max(0, (this.clock - mover.start) / mover.duration));
      const e = mover.inflow ? t * t : ease(t);
      const at = { x: mix(mover.a.x, mover.b.x, e), y: mix(mover.a.y, mover.b.y, e) + (mover.inflow ? 0 : HOP * Math.sin(Math.PI * t)), z: mix(mover.a.z, mover.b.z, e) };
      const origin = mover.from === OUTSIDE ? mover.to : mover.from;
      const target = mover.to === OUTSIDE ? mover.from : mover.to;
      if (mover.inflow) { put(at, pileForm(pile.source), Math.min(1, t * 4, (1 - t) * 8), 0, 0); continue; }
      const a = pileForm(origin);
      const b = pileForm(target);
      const form = { width: mix(a.width, b.width, e), depth: mix(a.depth, b.depth, e), ink: mix(a.ink, b.ink, e), accent: mix(a.accent, b.accent, e) };
      const size = mover.from === OUTSIDE ? e : mover.to === OUTSIDE ? 1 - e : 1;
      put(at, form, size, mix(this.fade[origin], this.fade[target], e), mix(isDeadPile(origin) ? 1 : 0, isDeadPile(target) ? 1 : 0, e));
    }
    return n;
  }
}
