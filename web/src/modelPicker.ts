import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export interface AnswererModel { id: string; label: string; efforts: string[] }

export interface AnswererSource {
  id: string;
  kind: "agent" | "api";
  name: string;
  protocol: string | null;
  models: AnswererModel[];
  default_model: string | null;
  custom_model: boolean;
  demonstration?: boolean;
  error?: string | null;
}

export interface AnswererCurrent { source: string | null; model: string | null; effort: string | null }
export interface FavoriteRef { source: string; model: string }

export interface AnswerersView {
  sources: AnswererSource[];
  current: AnswererCurrent;
  favorites: FavoriteRef[];
}

export interface PickerRow {
  key: string;
  source: AnswererSource;
  model: AnswererModel;
  favorite: boolean;
  current: boolean;
}

export type PickerTab = "favorites" | string;

export const FAVORITES: PickerTab = "favorites";
export const MAX_JUMP = 9;

export const effortName = (effort: string | null, ui: UILanguage = getUILanguage()): string => {
  const efforts = MESSAGES[ui].modelSetup.picker.efforts as Record<string, string>;
  return effort === null ? efforts.default : efforts[effort] ?? effort;
};

export const rowKey = (source: string, model: string): string => `${source.length}:${source}${model}`;

const sameRef = (a: FavoriteRef, b: FavoriteRef) => a.source === b.source && a.model === b.model;

export function isFavorite(view: AnswerersView, source: string, model: string): boolean {
  return view.favorites.some((item) => sameRef(item, { source, model }));
}

export function toggleFavorite(favorites: FavoriteRef[], ref: FavoriteRef): FavoriteRef[] {
  return favorites.some((item) => sameRef(item, ref))
    ? favorites.filter((item) => !sameRef(item, ref))
    : [...favorites, ref];
}

export function shortModel(id: string): string {
  const tail = id.split("/").pop() ?? id;
  return tail || id;
}

export const DEFAULT_MODEL = "";

function agentDefault(source: AnswererSource, ui: UILanguage): AnswererModel[] {
  if (source.kind !== "agent" || source.default_model !== null) return [];
  return [{ id: DEFAULT_MODEL, label: MESSAGES[ui].modelSetup.picker.defaultModel, efforts: source.models[0]?.efforts ?? [] }];
}

function withCurrent(view: AnswerersView, source: AnswererSource, ui: UILanguage): AnswererModel[] {
  const { current } = view;
  const models = [...agentDefault(source, ui), ...source.models];
  const missing = current.source === source.id && current.model !== null
    && !models.some((model) => model.id === current.model);
  return missing ? [{ id: current.model!, label: current.model!, efforts: [] }, ...models] : models;
}

function rowsOf(view: AnswerersView, source: AnswererSource, ui: UILanguage): PickerRow[] {
  return withCurrent(view, source, ui).map((model) => ({
    key: rowKey(source.id, model.id),
    source,
    model,
    favorite: isFavorite(view, source.id, model.id),
    current: view.current.source === source.id && currentModelId(view, source) === model.id,
  }));
}

function currentModelId(view: AnswerersView, source: AnswererSource): string | null {
  return view.current.model ?? source.default_model ?? (source.kind === "agent" ? DEFAULT_MODEL : null);
}

function favoriteRows(view: AnswerersView, ui: UILanguage): PickerRow[] {
  const all = view.sources.flatMap((source) => rowsOf(view, source, ui));
  return view.favorites.flatMap((ref) => {
    const found = all.find((row) => row.source.id === ref.source && row.model.id === ref.model);
    if (found) return [found];
    const source = view.sources.find((item) => item.id === ref.source);
    if (!source?.custom_model) return [];
    return [{ key: rowKey(source.id, ref.model), source, model: { id: ref.model, label: ref.model, efforts: [] }, favorite: true, current: false }];
  });
}

function score(row: PickerRow, terms: string[]): number | null {
  const label = row.model.label.toLowerCase();
  const hay = `${row.source.name} ${row.model.label} ${row.model.id}`.toLowerCase();
  if (!terms.every((term) => hay.includes(term))) return null;
  const first = terms[0];
  if (label === terms.join(" ")) return 0;
  if (label.startsWith(first)) return 1;
  if (label.split(/[\s/._-]+/).some((word) => word.startsWith(first))) return 2;
  return 3;
}

export function searchRows(view: AnswerersView, query: string, ui: UILanguage = getUILanguage()): PickerRow[] {
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  const scored = view.sources.flatMap((source) => rowsOf(view, source, ui))
    .map((row, order) => ({ row, order, rank: score(row, terms) }))
    .filter((item): item is { row: PickerRow; order: number; rank: number } => item.rank !== null);
  scored.sort((a, b) => a.rank - b.rank || Number(b.row.favorite) - Number(a.row.favorite) || a.order - b.order);
  return scored.map((item) => item.row);
}

export function tabRows(view: AnswerersView, tab: PickerTab, ui: UILanguage = getUILanguage()): PickerRow[] {
  if (tab === FAVORITES) return favoriteRows(view, ui);
  const source = view.sources.find((item) => item.id === tab);
  if (!source) return [];
  const rows = rowsOf(view, source, ui);
  return [...rows.filter((row) => row.favorite), ...rows.filter((row) => !row.favorite)];
}

const MODEL_NAME = /^[a-zA-Z0-9._:/@+-]{1,200}$/;

export function customRow(
  view: AnswerersView,
  tab: PickerTab,
  query: string,
  found: PickerRow[],
  ui: UILanguage = getUILanguage(),
): PickerRow | null {
  const name = query.trim();
  const source = view.sources.find((item) => item.id === tab);
  if (!source?.custom_model || !MODEL_NAME.test(name) || found.some((row) => row.source.id === source.id && row.model.id === name)) return null;
  return {
    key: rowKey(source.id, `custom:${name}`),
    source,
    model: { id: name, label: formatMessage(MESSAGES[ui].modelSetup.picker.useCustomModel, { name }), efforts: [] },
    favorite: false,
    current: false,
  };
}

export function visibleRows(view: AnswerersView, tab: PickerTab, query: string, ui: UILanguage = getUILanguage()): PickerRow[] {
  if (!query.trim()) return tabRows(view, tab, ui);
  const found = searchRows(view, query, ui);
  const custom = customRow(view, tab, query, found, ui);
  return custom ? [...found, custom] : found;
}

export function tabs(view: AnswerersView): PickerTab[] {
  return [...(view.favorites.length > 0 ? [FAVORITES] : []), ...view.sources.map((source) => source.id)];
}

export function initialTab(view: AnswerersView, ui: UILanguage = getUILanguage()): PickerTab {
  if (favoriteRows(view, ui).length > 0) return FAVORITES;
  return view.current.source && view.sources.some((item) => item.id === view.current.source)
    ? view.current.source
    : view.sources[0]?.id ?? FAVORITES;
}

export function adjacentTab(view: AnswerersView, tab: PickerTab, step: 1 | -1): PickerTab {
  const list = tabs(view);
  if (list.length === 0) return tab;
  const index = list.indexOf(tab);
  return list[(index + step + list.length) % list.length];
}

export function currentRow(view: AnswerersView, ui: UILanguage = getUILanguage()): PickerRow | null {
  const source = view.sources.find((item) => item.id === view.current.source);
  return source ? rowsOf(view, source, ui).find((row) => row.current) ?? null : null;
}

export interface KeyLike { key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }

export const modPressed = (event: KeyLike, mac: boolean): boolean => (mac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey);

export function jumpIndex(event: KeyLike, mac: boolean): number | null {
  if (!modPressed(event, mac) || event.altKey || event.shiftKey || !/^[1-9]$/.test(event.key)) return null;
  return Number(event.key) - 1;
}

export type PickerCommand = "toggle" | "effort" | "previous" | "next";

export function pickerCommand(event: KeyLike, mac: boolean): PickerCommand | null {
  if (!modPressed(event, mac) || event.altKey || !event.shiftKey) return null;
  const key = event.key.toLowerCase();
  if (key === "m") return "toggle";
  if (key === "e") return "effort";
  if (key === "arrowup") return "previous";
  if (key === "arrowdown") return "next";
  return null;
}

export interface Choice { source: string; model: string | null; effort: string | null }

export function choose(view: AnswerersView, row: PickerRow, effort?: string | null): Choice {
  const keep = view.current.effort !== null && row.model.efforts.includes(view.current.effort) ? view.current.effort : null;
  const next = effort === undefined ? keep : effort;
  const keepsDefault = row.source.kind === "agent" && row.model.id === row.source.default_model
    && view.current.source === row.source.id && view.current.model === null;
  const model = row.model.id === DEFAULT_MODEL || keepsDefault ? null : row.model.id;
  return { source: row.source.id, model, effort: next };
}

export function chipText(
  view: AnswerersView | null,
  ui: UILanguage = getUILanguage(),
): { model: string; effort: string | null; source: string | null } {
  const row = view ? currentRow(view, ui) : null;
  if (!view || !row) return { model: MESSAGES[ui].modelSetup.picker.selectModel, effort: null, source: null };
  if (row.model.id === DEFAULT_MODEL) return { model: row.source.name, effort: view.current.effort ? effortName(view.current.effort, ui) : null, source: row.source.name };
  return { model: shortModel(row.model.label), effort: view.current.effort ? effortName(view.current.effort, ui) : null, source: row.source.name };
}
