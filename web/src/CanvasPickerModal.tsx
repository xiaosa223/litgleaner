import { FolderKanban, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { canvasApi, topicApi } from "./api";
import type { BBox, CanvasNode, CanvasSummary } from "./canvas/types";
import { useI18n } from "./i18n";
import { paths } from "./router";
import type { TopicSummary } from "./topicView";
import { Modal, SpaLink } from "./ui";
import { Wait } from "./Wait";

interface CanvasOption {
  canvas: CanvasSummary;
  topicName: string;
}

function overlaps(a: { x: number; y: number; w: number; h: number }, b: { x: number; y: number; w: number; h: number }) {
  return a.x < b.x + b.w + 24 && a.x + a.w + 24 > b.x && a.y < b.y + b.h + 24 && a.y + a.h + 24 > b.y;
}

function nextSpot(nodes: CanvasNode[], w = 232, h = 110): { x: number; y: number } {
  const taken = nodes
    .filter((n) => n.kind !== "frame")
    .map((n) => ({ x: n.x, y: n.y, w: n.w ?? 240, h: n.h ?? 130 }));
  for (let row = 0; row < 40; row++) {
    for (let col = 0; col < 4; col++) {
      const box = { x: 120 + col * 280, y: 120 + row * 160, w, h };
      if (!taken.some((other) => overlaps(box, other))) return { x: box.x, y: box.y };
    }
  }
  const bottom = taken.reduce((max, b) => Math.max(max, b.y + b.h), 120);
  return { x: 120, y: bottom + 36 };
}

export async function placePaperOnCanvas(canvasId: string, paperId: string): Promise<{ existed: boolean }> {
  const view = await canvasApi.view(canvasId);
  if (view.nodes.some((n) => n.kind === "paper" && n.paper_id === paperId)) return { existed: true };
  const spot = nextSpot(view.nodes, 232, 110);
  await canvasApi.addNode(canvasId, { kind: "paper", paper_id: paperId, x: Math.round(spot.x), y: Math.round(spot.y) });
  return { existed: false };
}

export async function placeExcerptOnCanvas(
  canvasId: string,
  payload: { paperId: string; quote: string; page: number | null; bbox?: BBox },
): Promise<void> {
  const view = await canvasApi.view(canvasId);
  const host = view.nodes.find((n) => n.kind === "paper" && n.paper_id === payload.paperId);
  const count = view.nodes.filter((n) => n.kind === "excerpt" && n.paper_id === payload.paperId).length;
  const spot = host ? { x: host.x + 270, y: host.y + 24 * count } : nextSpot(view.nodes, 250, 140);
  await canvasApi.addNode(canvasId, {
    kind: "excerpt",
    paper_id: payload.paperId,
    quote: payload.quote,
    page: payload.page ?? undefined,
    bbox: payload.bbox,
    excerpt_source: "fulltext",
    x: Math.round(spot.x),
    y: Math.round(spot.y),
  });
}

export function CanvasPickerModal({
  title,
  preferredTopicId,
  preview,
  onSelect,
  onClose,
}: {
  title?: string;
  preferredTopicId?: string | null;
  preview?: string | null;
  onSelect: (canvas: Pick<CanvasSummary, "id" | "question">) => Promise<void> | void;
  onClose: () => void;
}) {
  const { msg, t } = useI18n();
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [options, setOptions] = useState<CanvasOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [topicId, setTopicId] = useState(preferredTopicId ?? "");
  const [question, setQuestion] = useState("");
  const loadFailedRef = useRef(msg.canvasPicker.loadFailed);
  loadFailedRef.current = msg.canvasPicker.loadFailed;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    topicApi.list()
      .then(async (topicList) => {
        if (!alive) return;
        setTopics(topicList);
        setTopicId((prev) => (prev && topicList.some((tp) => tp.id === prev) ? prev : preferredTopicId && topicList.some((tp) => tp.id === preferredTopicId) ? preferredTopicId : topicList[0]?.id ?? ""));
        const lists = await Promise.all(
          topicList.map(async (topic) => ({
            topic,
            canvases: await canvasApi.list(topic.id),
          })),
        );
        if (!alive) return;
        const rows: CanvasOption[] = [];
        const sorted = [...lists].sort((a, b) => (a.topic.id === preferredTopicId ? -1 : b.topic.id === preferredTopicId ? 1 : 0));
        for (const group of sorted) {
          for (const canvas of group.canvases) rows.push({ canvas, topicName: group.topic.name });
        }
        setOptions(rows);
      })
      .catch((cause: unknown) => {
        if (alive) setError(cause instanceof Error ? cause.message : loadFailedRef.current);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [preferredTopicId]);

  const choose = async (canvas: Pick<CanvasSummary, "id" | "question">) => {
    if (busyId || creating) return;
    setBusyId(canvas.id);
    setError(null);
    try {
      await onSelect(canvas);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : msg.canvasPicker.placeFailed);
      setBusyId(null);
    }
  };

  const createAndChoose = async () => {
    const q = question.trim();
    if (!topicId || !q || creating || busyId) return;
    setCreating(true);
    setError(null);
    try {
      const created = await canvasApi.create(topicId, q, []);
      await onSelect({ id: created.id, question: created.question });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : msg.canvasPicker.createFailed);
      setCreating(false);
    }
  };

  return (
    <Modal title={title ?? msg.canvasPicker.title} onClose={onClose} width={520}>
      {preview && <blockquote className="author" style={{ marginBottom: 12 }}>{t(msg.canvas.quoteWrap, { quote: preview })}</blockquote>}
      {loading && <Wait>{msg.canvasPicker.loading}</Wait>}
      {error && <div className="error-banner" role="alert" style={{ marginBottom: 10, borderRadius: 8 }}>{error}</div>}
      {!loading && options.length > 0 && (
        <div className="canvas-pick-list" role="list" aria-label={msg.canvasPicker.listAria}>
          {options.map(({ canvas, topicName }) => (
            <button key={canvas.id} type="button" className="canvas-pick-item" disabled={busyId !== null || creating}
              onClick={() => void choose(canvas)}>
              <FolderKanban size={15} aria-hidden />
              <div className="canvas-pick-main">
                <div className="canvas-pick-q">{canvas.question}</div>
                <div className="canvas-pick-meta">{t(msg.canvasPicker.itemMeta, { topic: topicName, papers: canvas.papers, notes: canvas.notes })}</div>
              </div>
            </button>
          ))}
        </div>
      )}
      {!loading && topics.length === 0 && (
        <p className="tag">{msg.canvasPicker.noTopicsPrefix}<SpaLink href={paths.topics}>{msg.canvasPicker.noTopicsLink}</SpaLink>{msg.canvasPicker.noTopicsSuffix}</p>
      )}
      {!loading && topics.length > 0 && (
        <div className="canvas-pick-new">
          <div className="lbl" style={{ marginTop: options.length > 0 ? 14 : 0 }}>{msg.canvasPicker.newHeading}</div>
          {topics.length > 1 && (
            <select className="pick" style={{ width: "100%", marginBottom: 8 }} aria-label={msg.canvasPicker.topicAria} value={topicId}
              onChange={(e) => setTopicId(e.target.value)} disabled={creating || busyId !== null}>
              {topics.map((topic) => <option key={topic.id} value={topic.id}>{topic.name}</option>)}
            </select>
          )}
          <div className="canvas-pick-row">
            <input className="field" value={question} onChange={(e) => setQuestion(e.target.value)}
              placeholder={msg.canvasPicker.questionPlaceholder} maxLength={300}
              onKeyDown={(e) => { if (e.key === "Enter" && question.trim()) void createAndChoose(); }}
              disabled={creating || busyId !== null} />
            <button type="button" className="primary sm" disabled={!question.trim() || !topicId || creating || busyId !== null}
              onClick={() => void createAndChoose()}>
              <Plus size={14} aria-hidden />{creating ? msg.canvasPicker.creatingBtn : msg.canvasPicker.createBtn}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}
