import type { ReadingStatus } from "../types";

export type NodeKind = "paper" | "excerpt" | "note" | "frame";
export type NoteTag = "idea" | "question" | "gap" | "conclusion";
export type EdgeType = "support" | "rebut" | "cause" | "premise" | "example" | "contrast" | "related";
export type ExcerptSource = "abstract" | "fulltext";
export type BBox = [number, number, number, number];

export interface Canvas {
  id: string;
  topic_id: string;
  question: string;
  goal_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface CanvasSummary extends Canvas {
  papers: number;
  notes: number;
  edges: number;
}

export interface CanvasNode {
  id: string;
  canvas_id: string;
  kind: NodeKind;
  x: number;
  y: number;
  w: number | null;
  h: number | null;
  paper_id: string | null;
  label: string | null;
  quote: string | null;
  page: number | null;
  bbox: BBox | null;
  excerpt_source: ExcerptSource | null;
  text: string | null;
  tag: NoteTag | null;
  resolved: boolean;
  change_mind: string | null;
  decided_at: string | null;
  name: string | null;
  created_at: string;
  updated_at: string;
}

export interface CanvasEdge {
  id: string;
  canvas_id: string;
  source_id: string;
  target_id: string;
  type: EdgeType;
  reason: string | null;
  answered: boolean;
  created_at: string;
  updated_at: string;
}

export interface PaperBrief {
  paper_id: string;
  title: string;
  year: string | null;
  venue: string | null;
  authors: string[];
  reading_status: ReadingStatus | null;
  has_pdf: boolean;
  abstract: string | null;
}

export interface CanvasChecks {
  ungrounded_conclusions: string[];
  unanswered_rebuttals: string[];
  open_questions: string[];
  lonely_notes: string[];
}

export interface Citation {
  citing_paper_id: string;
  cited_paper_id: string;
}

export interface CanvasView {
  canvas: Canvas;
  nodes: CanvasNode[];
  edges: CanvasEdge[];
  papers: PaperBrief[];
  citations: Citation[];
  checks: CanvasChecks;
}

export interface CanvasChange {
  node: CanvasNode | null;
  edge: CanvasEdge | null;
  removed_edge_ids: string[];
  restored_edge_ids: string[];
  checks: CanvasChecks;
}

export interface NodeCreate {
  kind: NodeKind;
  x: number;
  y: number;
  w?: number;
  h?: number;
  paper_id?: string;
  label?: string;
  quote?: string;
  page?: number;
  bbox?: BBox;
  excerpt_source?: ExcerptSource;
  text?: string;
  tag?: NoteTag;
  name?: string;
}

export interface NodePatch {
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  label?: string | null;
  text?: string;
  tag?: NoteTag;
  resolved?: boolean;
  change_mind?: string | null;
  name?: string;
}

export interface EdgeCreate {
  source_id: string;
  target_id: string;
  type: EdgeType;
  reason?: string;
}

export interface EdgePatch {
  type?: EdgeType;
  reason?: string | null;
  answered?: boolean;
  flip?: boolean;
}

export interface LayoutItem {
  id: string;
  x: number;
  y: number;
  w?: number;
  h?: number;
}
