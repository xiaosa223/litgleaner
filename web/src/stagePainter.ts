import {
  BoxGeometry, BufferAttribute, Color, DoubleSide, DynamicDrawUsage, Group, InstancedMesh, Matrix4, Mesh, MeshBasicMaterial,
  OrthographicCamera, PlaneGeometry, SRGBColorSpace, Scene, WebGLRenderer,
} from "three";
import { CARD_STRIDE, StageMotion } from "./surveyMotion";
import { COLUMNS, GATES, HOVER, LANE_GAP, SPACING, columnX, deadZ, gateX, laneZ, pile, queuedScene, type StageScene } from "./surveyScene";

export interface StagePalette { surface: string; text: string; accent: string; ok: string; warn: string }
export interface StageView { width: number; height: number; columns: number; focusColumn: number }

const CAPACITY = 2048;
const DEPTH_TO_RIGHT = 0.42;
const DEPTH_TO_UP = 0.5;
const CENTER_Y = 0.6;
const CAMERA_Z = 40;
const MIN_VISIBLE_HEIGHT = 3.5;
const SIDE_MARGIN = 0.45;
const WARN_MIX = 0.75;
const FOCUS_MS = 420;
const FACE_LIGHT = [0.62, 0.62, 1, 0.45, 0.8, 0.55];
const GATE_HEIGHT = 1.35;
const GATE_MARGIN = 0.42;
const POST = 0.034;
const LANE_WIDTH = 0.03;
const LANE_LEAD = 1.6;
const LANE_TAIL = 0.6;
const SCAN_REACH = 0.36;
const SCAN_MS = 1500;
const IDLE_INK = 0.16;
const LANE_INK = 0.13;
const PASSED_MIX = 0.7;

function shadedBox(): BoxGeometry {
  const box = new BoxGeometry(1, 1, 1);
  const light = new Float32Array(72);
  FACE_LIGHT.forEach((value, face) => light.fill(value, face * 12, face * 12 + 12));
  box.setAttribute("color", new BufferAttribute(light, 3));
  return box;
}

type Rgb = [number, number, number];

function readRgb(style: string): Rgb {
  const rgb = new Color().setStyle(style).getRGB({ r: 0, g: 0, b: 0 }, SRGBColorSpace);
  return [rgb.r, rgb.g, rgb.b];
}

const blend = (from: Rgb, to: Rgb, amount: number): Rgb =>
  [from[0] + (to[0] - from[0]) * amount, from[1] + (to[1] - from[1]) * amount, from[2] + (to[2] - from[2]) * amount];

const paint = (target: Color, rgb: Rgb): Color => target.setRGB(rgb[0], rgb[1], rgb[2], SRGBColorSpace);

const flat = (opacity = 1): MeshBasicMaterial =>
  new MeshBasicMaterial({ transparent: opacity < 1, opacity, depthWrite: opacity === 1, side: DoubleSide });

export class StagePainter {
  private readonly renderer: WebGLRenderer;
  private readonly world = new Scene();
  private readonly camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 200);
  private readonly stage = new Group();
  private readonly motion = new StageMotion();
  private readonly box = shadedBox();
  private readonly plane = new PlaneGeometry(1, 1);
  private readonly cardMaterial = new MeshBasicMaterial({ vertexColors: true });
  private readonly cards: InstancedMesh;
  private readonly buffer = new Float32Array(CAPACITY * CARD_STRIDE);
  private readonly laneMaterial = flat();
  private readonly gateMaterials = Array.from({ length: GATES }, () => flat());
  private readonly paneMaterial = flat(0.07);
  private readonly beamMaterial = flat(0.95);
  private readonly glowMaterial = flat(0.16);
  private readonly pane = new Mesh(this.plane, this.paneMaterial);
  private readonly beam = new Mesh(this.box, this.beamMaterial);
  private readonly glow = new Mesh(this.box, this.glowMaterial);
  private colors: Record<keyof StagePalette, Rgb> = { surface: [1, 1, 1], text: [0, 0, 0], accent: [0, 0, 1], ok: [0, 1, 0], warn: [1, 0, 0] };
  private readonly matrix = new Matrix4();
  private readonly tint = new Color();
  private fixtures = new Group();
  private scene: StageScene = queuedScene();
  private lanes = 0;
  private focus = 0;
  private focusGoal = 0;
  private focused = false;
  private clock = 0;

  constructor(canvas: HTMLCanvasElement) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    this.renderer.setClearColor(0x000000, 0);
    this.cards = new InstancedMesh(this.box, this.cardMaterial, CAPACITY);
    this.cards.instanceMatrix.setUsage(DynamicDrawUsage);
    this.cards.frustumCulled = false;
    this.cards.count = 0;
    this.pane.rotation.y = Math.PI / 2;
    this.stage.matrixAutoUpdate = false;
    this.stage.matrix.set(1, 0, -DEPTH_TO_RIGHT, 0, 0, 1, -DEPTH_TO_UP, 0, 0, 0, 1, 0, 0, 0, 0, 1);
    this.stage.add(this.cards, this.pane, this.glow, this.beam, this.fixtures);
    this.world.add(this.stage);
  }

  setPalette(palette: StagePalette): void {
    this.colors = {
      surface: readRgb(palette.surface), text: readRgb(palette.text), accent: readRgb(palette.accent),
      ok: readRgb(palette.ok), warn: readRgb(palette.warn),
    };
    this.recolor();
  }

  setScene(scene: StageScene, instant: boolean): void {
    this.scene = scene;
    this.motion.apply(scene, instant);
    if (scene.lanes !== this.lanes) this.buildFixtures(scene.lanes);
    this.recolor();
    const depth = this.gateDepth();
    const active = scene.activeGate;
    this.pane.visible = active !== null;
    if (active !== null) {
      this.pane.position.set(gateX(active), GATE_HEIGHT / 2, 0);
      this.pane.scale.set(depth, GATE_HEIGHT, 1);
    }
    this.beam.scale.set(0.02, 0.014, depth);
    this.glow.scale.set(0.16, 0.014, depth);
  }

  setView(view: StageView): number {
    this.renderer.setSize(view.width, view.height, false);
    const aspect = view.width / view.height;
    const span = Math.max(view.columns * SPACING + SIDE_MARGIN * 2, MIN_VISIBLE_HEIGHT * aspect);
    this.camera.left = -span / 2;
    this.camera.right = span / 2;
    this.camera.top = span / aspect / 2;
    this.camera.bottom = -span / aspect / 2;
    this.camera.updateProjectionMatrix();
    this.focusGoal = view.columns >= COLUMNS ? 0 : columnX(view.focusColumn);
    if (!this.focused) this.focus = this.focusGoal;
    this.focused = true;
    return (view.width * SPACING) / span;
  }

  frame(elapsedMs: number): boolean {
    this.clock += elapsedMs;
    this.motion.step(elapsedMs);
    this.paintCards();
    const gap = this.focusGoal - this.focus;
    this.focus = Math.abs(gap) < 0.002 || elapsedMs === 0 ? this.focusGoal : this.focus + gap * Math.min(1, elapsedMs / FOCUS_MS);
    this.camera.position.set(this.focus, CENTER_Y, CAMERA_Z);
    const scanning = this.paintScan();
    this.renderer.render(this.world, this.camera);
    return this.motion.animating || scanning || this.focus !== this.focusGoal;
  }

  dispose(): void {
    this.renderer.forceContextLoss();
    this.renderer.dispose();
    this.box.dispose();
    this.plane.dispose();
    this.cards.dispose();
    for (const material of [this.cardMaterial, this.laneMaterial, this.paneMaterial, this.beamMaterial, this.glowMaterial, ...this.gateMaterials]) material.dispose();
  }

  private gateDepth(): number {
    return (this.scene.lanes - 1) * LANE_GAP + GATE_MARGIN * 2;
  }

  private paintCards(): void {
    const count = this.motion.write(this.buffer);
    const { surface, text, accent, warn } = this.colors;
    for (let i = 0; i < count; i++) {
      const at = i * CARD_STRIDE;
      const b = this.buffer;
      this.matrix.makeScale(b[at + 3], b[at + 4], b[at + 5]).setPosition(b[at], b[at + 1], b[at + 2]);
      this.cards.setMatrixAt(i, this.matrix);
      const tone = blend(blend(blend(surface, text, b[at + 6]), accent, b[at + 7]), warn, b[at + 8] * WARN_MIX);
      this.cards.setColorAt(i, paint(this.tint, tone));
    }
    this.cards.count = count;
    this.cards.instanceMatrix.needsUpdate = true;
    if (this.cards.instanceColor) this.cards.instanceColor.needsUpdate = true;
  }

  private paintScan(): boolean {
    const active = this.scene.activeGate;
    const scanning = active !== null && this.scene.modelAtWork && this.scene.cards[pile.gate(active)] > 0;
    this.beam.visible = scanning;
    this.glow.visible = scanning;
    if (!scanning) return false;
    const phase = (this.clock % SCAN_MS) / SCAN_MS;
    const sweep = phase < 0.5 ? phase * 2 : 2 - phase * 2;
    const x = gateX(active) + (sweep * 2 - 1) * SCAN_REACH;
    this.beam.position.set(x, HOVER + 0.06, 0);
    this.glow.position.set(x, HOVER + 0.06, 0);
    return true;
  }

  private recolor(): void {
    const { surface, text, accent, ok } = this.colors;
    paint(this.laneMaterial.color, blend(surface, text, LANE_INK));
    for (const material of [this.paneMaterial, this.beamMaterial, this.glowMaterial]) paint(material.color, accent);
    this.gateMaterials.forEach((material, gate) => {
      if (gate === this.scene.activeGate) paint(material.color, accent);
      else if (gate < this.scene.passedGates) paint(material.color, blend(surface, ok, PASSED_MIX));
      else paint(material.color, blend(surface, text, IDLE_INK));
    });
  }

  private bar(material: MeshBasicMaterial, x: number, y: number, z: number, width: number, height: number, depth: number): Mesh {
    const mesh = new Mesh(this.box, material);
    mesh.position.set(x, y, z);
    mesh.scale.set(width, height, depth);
    return mesh;
  }

  private buildFixtures(lanes: number): void {
    this.lanes = lanes;
    this.stage.remove(this.fixtures);
    this.fixtures = new Group();
    const from = columnX(0) - LANE_LEAD;
    const to = columnX(COLUMNS - 1) + LANE_TAIL;
    for (let lane = 0; lane < lanes; lane++) {
      this.fixtures.add(this.bar(this.laneMaterial, (from + to) / 2, 0.002, laneZ(lane, lanes), to - from, 0.004, LANE_WIDTH));
    }
    const back = laneZ(0, lanes) - GATE_MARGIN;
    const front = Math.min(laneZ(lanes - 1, lanes) + GATE_MARGIN, deadZ(lanes) - 0.32);
    for (let gate = 0; gate < GATES; gate++) {
      const material = this.gateMaterials[gate];
      const x = gateX(gate);
      this.fixtures.add(
        this.bar(material, x, GATE_HEIGHT / 2, back, POST, GATE_HEIGHT, POST),
        this.bar(material, x, GATE_HEIGHT / 2, front, POST, GATE_HEIGHT, POST),
        this.bar(material, x, GATE_HEIGHT, (back + front) / 2, POST, POST, front - back + POST),
      );
    }
    this.stage.add(this.fixtures);
  }
}
