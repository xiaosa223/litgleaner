import { createContext, useContext } from "react";
import { getUILanguage, MESSAGES } from "../i18n/helpers.ts";
import type { Chain } from "./graph";
import type { CanvasStore } from "./useCanvas";
import type { CanvasView, PaperBrief } from "./types";

export interface CanvasUi {
  store: CanvasStore;
  view: CanvasView;
  papers: ReadonlyMap<string, PaperBrief>;
  editing: string | null;
  setEditing: (id: string | null) => void;
  fresh: string | null;
  chain: Chain | null;
  chainMode: boolean;
  toggleChain: () => void;
  single: string | null;
  selectedEdge: string | null;
  reasons: boolean;
  peek: (nodeId: string) => void;
  selectEdge: (edgeId: string) => void;
  focusNode: (nodeId: string) => void;
  createNote: (at: { x: number; y: number }, linkFrom?: string, avoid?: boolean) => void;
  makeFrame: (center: { x: number; y: number }) => void;
  askChange: (nodeId: string) => void;
  toast: (text: string) => void;
}

export const CanvasContext = createContext<CanvasUi | null>(null);

export function useCanvasUi(): CanvasUi {
  const ui = useContext(CanvasContext);
  if (!ui) throw new Error(MESSAGES[getUILanguage()].canvas.contextMissingError);
  return ui;
}
