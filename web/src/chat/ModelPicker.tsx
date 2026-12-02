import { Popover } from "@base-ui/react/popover";
import { useEffect, useRef, useState } from "react";
import { useI18n } from "../i18n";
import {
  adjacentTab, choose, chipText, FAVORITES, initialTab, jumpIndex, pickerCommand, tabs, toggleFavorite, visibleRows,
  type AnswerersView, type Choice, type FavoriteRef, type PickerRow, type PickerTab,
} from "../modelPicker";
import { MAC, MOD } from "../platform";
import { EffortColumn, Rail, Row, SourceIcon } from "./ModelPickerParts";
import "./modelPicker.css";

const pickers: HTMLElement[] = [];

function isPrimary(trigger: HTMLElement): boolean {
  const visible = pickers.filter((item) => item.isConnected && item.getClientRects().length > 0);
  const focused = visible.find((item) => item.closest(".chat-composer")?.contains(document.activeElement));
  return (focused ?? visible[0]) === trigger;
}

export interface ModelPickerProps {
  view: AnswerersView | null;
  label: string;
  placeholder?: string;
  onChoose: (choice: Choice) => Promise<void>;
  onFavorites?: (favorites: FavoriteRef[]) => Promise<void>;
  onOpen?: () => void;
  onManage?: () => void;
  disabled?: boolean;
}

export function ModelPicker({ view, label, placeholder, onChoose, onFavorites, onOpen, onManage, disabled = false }: ModelPickerProps) {
  const { ui, msg, t } = useI18n();
  const mp = msg.modelSetup.picker;
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<PickerTab>(FAVORITES);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const effortRef = useRef<HTMLDivElement>(null);
  const effortFirst = useRef(false);
  const rows = view ? visibleRows(view, tab, query, ui) : [];
  const highlighted: PickerRow | null = rows[Math.min(active, rows.length - 1)] ?? null;
  const searching = query.trim().length > 0;
  const showRail = Boolean(view) && !searching && tabs(view!).length > 1;
  const chip = view || !placeholder ? chipText(view, ui) : { model: placeholder, effort: null, source: null };

  const show = (focusEffort = false) => {
    if (!view || disabled) return;
    const start = initialTab(view, ui);
    const index = visibleRows(view, start, "", ui).findIndex((row) => row.current);
    setTab(start);
    setQuery("");
    setActive(Math.max(index, 0));
    effortFirst.current = focusEffort;
    setOpen(true);
    onOpen?.();
  };
  const showRef = useRef(show);
  showRef.current = show;
  const openRef = useRef(open);
  openRef.current = open;

  const pick = async (row: PickerRow, effort?: string | null) => {
    if (!view || busy) return;
    setBusy(true);
    try {
      await onChoose(choose(view, row, effort));
      setOpen(false);
    } finally {
      setBusy(false);
    }
  };
  const star = onFavorites && view
    ? (row: PickerRow) => void onFavorites(toggleFavorite(view.favorites, { source: row.source.id, model: row.model.id }))
    : null;
  const focusEffort = () => {
    const column = effortRef.current;
    (column?.querySelector<HTMLElement>('[aria-pressed="true"]') ?? column?.querySelector<HTMLElement>("button"))?.focus();
  };
  const focusRail = () => {
    const popup = search.current?.closest(".mp-popup");
    popup?.querySelector<HTMLElement>('[data-mp-tab][aria-selected="true"]')?.focus();
  };

  useEffect(() => {
    const element = trigger.current;
    if (!element) return;
    pickers.push(element);
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || !isPrimary(element)) return;
      const command = pickerCommand(event, MAC);
      if (command === "toggle" || command === "effort") {
        event.preventDefault();
        if (openRef.current) setOpen(false);
        else showRef.current(command === "effort");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      pickers.splice(pickers.indexOf(element), 1);
    };
  }, []);

  useEffect(() => {
    if (!open || !view) return;
    const onKey = (event: KeyboardEvent) => {
      const index = jumpIndex(event, MAC);
      const command = pickerCommand(event, MAC);
      if (index !== null && rows[index]) {
        event.preventDefault();
        event.stopPropagation();
        void pick(rows[index]);
      } else if (command === "previous" || command === "next") {
        event.preventDefault();
        event.stopPropagation();
        setTab(adjacentTab(view, tab, command === "next" ? 1 : -1));
        setQuery("");
        setActive(0);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  useEffect(() => {
    if (highlighted) document.getElementById(`mp-${highlighted.key}`)?.scrollIntoView({ block: "nearest" });
  }, [highlighted]);

  const source = view?.sources.find((item) => item.id === tab);
  return (
    <Popover.Root open={open} onOpenChange={(next) => (next ? show() : setOpen(false))}>
      <Popover.Trigger ref={trigger} className="mp-chip" disabled={disabled || !view}
        aria-label={t(mp.chipAria, { label, source: chip.source ?? "", model: chip.model })}
        title={t(mp.chipTitle, { mod: MOD })}>
        {view && <SourceIcon kind={view.sources.find((item) => item.id === view.current.source)?.kind ?? "api"} size={13} />}
        <span className="mp-chip-model">{chip.model}</span>
        {chip.effort && <span className="mp-chip-effort">{chip.effort}</span>}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="top" align="end" sideOffset={8} collisionPadding={8} className="mp-positioner">
          <Popover.Popup className="mp-popup" aria-label={label}
            initialFocus={() => (effortFirst.current ? effortRef.current?.querySelector<HTMLElement>("button") ?? search.current : search.current)}>
            {view && (
              <div className="mp-body" data-rail={showRail || undefined}>
                {showRail && <Rail view={view} tab={tab} onTab={(next) => { setTab(next); setActive(0); }} onLeave={() => search.current?.focus()} />}
                <div className="mp-main">
                  <input ref={search} className="mp-search" type="text" role="combobox" aria-expanded="true" aria-controls="mp-list"
                    aria-activedescendant={highlighted ? `mp-${highlighted.key}` : undefined} placeholder={mp.searchPlaceholder} value={query}
                    onChange={(event) => { setQuery(event.target.value); setActive(0); }}
                    onKeyDown={(event) => {
                      if (event.nativeEvent.isComposing) return;
                      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                        event.preventDefault();
                        setActive((value) => Math.max(0, Math.min(rows.length - 1, value + (event.key === "ArrowDown" ? 1 : -1))));
                      } else if (event.key === "Enter" && highlighted) {
                        event.preventDefault();
                        void pick(highlighted);
                      } else if (event.key === "ArrowRight" && highlighted?.model.efforts.length && event.currentTarget.selectionStart === query.length) {
                        event.preventDefault();
                        focusEffort();
                      } else if (event.key === "ArrowLeft" && !query) {
                        event.preventDefault();
                        focusRail();
                      }
                    }} />
                  <div className="mp-list" id="mp-list" role="listbox" aria-label={mp.listAria} aria-busy={busy}>
                    {rows.map((row, index) => (
                      <Row key={row.key} row={row} index={index} highlighted={row === highlighted} showSource={searching || tab === FAVORITES}
                        onHover={() => setActive(index)} onPick={() => void pick(row)} onStar={star && !row.key.includes("custom:") ? () => star(row) : null} />
                    ))}
                    {rows.length === 0 && <div className="mp-empty">{view.sources.length === 0 ? mp.emptyNoSources : mp.emptyNoMatch}</div>}
                  </div>
                  <div className="mp-foot">
                    {source?.error ? <span>{mp.catalogUnavailable}</span> : <span>{t(mp.shortcutFoot, { mod: MOD })}</span>}
                    {onManage && <button type="button" className="linkbtn" onClick={() => { setOpen(false); onManage(); }}>{mp.manageBtn}</button>}
                  </div>
                </div>
                {highlighted && highlighted.model.efforts.length > 0 && (
                  <EffortColumn row={highlighted} current={view.current.effort} columnRef={effortRef}
                    onPick={(effort) => void pick(highlighted, effort)} onLeave={() => search.current?.focus()} />
                )}
              </div>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
