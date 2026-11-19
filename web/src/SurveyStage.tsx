import { useEffect, useRef, useState } from "react";
import { COLUMNS, type StageScene } from "./surveyScene";
import type { StagePainter, StagePalette } from "./stagePainter";

const COMPACT_BELOW_PX = 720;
const COMPACT_COLUMNS = 3;
const MAX_FRAME_MS = 64;

type StageFailure = "load" | "webgl";

export interface StageLayout { compact: boolean; failure: StageFailure | null; columnPx: number | null }

function readPalette(): StagePalette {
  const css = getComputedStyle(document.documentElement);
  const token = (name: string) => css.getPropertyValue(name).trim();
  return { surface: token("--surface"), text: token("--text"), accent: token("--accent"), ok: token("--ok"), warn: token("--warn") };
}

const reducedMotion = (): boolean => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function SurveyStage({ scene, focusColumn, onLayout }: {
  scene: StageScene; focusColumn: number; onLayout: (layout: StageLayout) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [painter, setPainter] = useState<StagePainter | null>(null);
  const [failure, setFailure] = useState<StageFailure | null>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    let alive = true;
    let made: StagePainter | null = null;
    import("./stagePainter").then(({ StagePainter }) => {
      if (!alive || !canvas.current) return;
      try {
        made = new StagePainter(canvas.current);
        made.setPalette(readPalette());
        setPainter(made);
      } catch {
        setFailure("webgl");
      }
    }, () => { if (alive) setFailure("load"); });
    return () => { alive = false; made?.dispose(); };
  }, []);

  useEffect(() => {
    const node = box.current;
    if (!node) return;
    const measure = () => setSize({ width: Math.round(node.clientWidth), height: Math.round(node.clientHeight) });
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    measure();
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const node = box.current;
    if (!painter || !node) return;
    let frame = 0;
    let last = 0;
    let visible = true;
    const tick = (now: number) => {
      frame = 0;
      const still = reducedMotion();
      const more = painter.frame(still ? 0 : Math.min(MAX_FRAME_MS, now - last));
      last = now;
      if (more && !still) request();
    };
    const request = () => {
      if (frame !== 0 || !visible) return;
      frame = requestAnimationFrame(tick);
    };
    kick.current = () => { if (frame === 0) last = performance.now(); request(); };
    const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; kick.current(); });
    seen.observe(node);
    const theme = new MutationObserver(() => { painter.setPalette(readPalette()); kick.current(); });
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => { cancelAnimationFrame(frame); seen.disconnect(); theme.disconnect(); kick.current = () => {}; };
  }, [painter]);

  useEffect(() => {
    if (!size || size.width === 0) return;
    const compact = size.width < COMPACT_BELOW_PX;
    const drawable = painter !== null && size.height > 0;
    const columnPx = drawable ? painter.setView({ ...size, columns: compact ? COMPACT_COLUMNS : COLUMNS, focusColumn }) : null;
    onLayout({ compact, failure, columnPx: compact ? null : columnPx });
    kick.current();
  }, [painter, failure, size, focusColumn, onLayout]);

  useEffect(() => {
    if (!painter) return;
    painter.setScene(scene, reducedMotion());
    kick.current();
  }, [painter, scene]);

  return (
    <div ref={box} className="sflow-stage" data-off={failure !== null} aria-hidden>
      <canvas ref={canvas} />
    </div>
  );
}
