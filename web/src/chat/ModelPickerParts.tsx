import { Bot, Check, Cloud, Star } from "lucide-react";
import type { KeyboardEvent, RefObject } from "react";
import { useI18n } from "../i18n";
import { effortName, FAVORITES, type AnswerersView, type PickerRow, type PickerTab } from "../modelPicker";
import { MOD } from "../platform";

export function SourceIcon({ kind, size = 14 }: { kind: "agent" | "api" | "favorites"; size?: number }) {
  if (kind === "favorites") return <Star size={size} aria-hidden />;
  return kind === "agent" ? <Bot size={size} aria-hidden /> : <Cloud size={size} aria-hidden />;
}

function moveFocus(event: KeyboardEvent<HTMLElement>, selector: string, step: 1 | -1): boolean {
  const items = [...(event.currentTarget.closest("[data-mp-group]")?.querySelectorAll<HTMLElement>(selector) ?? [])];
  const index = items.indexOf(event.currentTarget);
  const next = items[index + step];
  if (!next) return false;
  event.preventDefault();
  next.focus();
  return true;
}

export function Rail({ view, tab, onTab, onLeave }: {
  view: AnswerersView; tab: PickerTab; onTab: (tab: PickerTab) => void; onLeave: () => void;
}) {
  const { msg } = useI18n();
  const mp = msg.modelSetup.picker;
  const entries: { id: PickerTab; name: string; kind: "agent" | "api" | "favorites" }[] = [
    ...(view.favorites.length > 0 ? [{ id: FAVORITES, name: mp.favoritesTab, kind: "favorites" as const }] : []),
    ...view.sources.map((source) => ({ id: source.id, name: source.name, kind: source.kind })),
  ];
  return (
    <div className="mp-rail" role="tablist" aria-orientation="vertical" aria-label={mp.providersAria} data-mp-group>
      {entries.map((entry) => (
        <button key={entry.id} type="button" role="tab" aria-selected={entry.id === tab} data-mp-tab
          tabIndex={entry.id === tab ? 0 : -1} title={entry.name} onClick={() => onTab(entry.id)}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              const step = event.key === "ArrowDown" ? 1 : -1;
              const target = entries[entries.findIndex((item) => item.id === entry.id) + step];
              if (target && moveFocus(event, "[data-mp-tab]", step)) onTab(target.id);
            } else if (event.key === "ArrowRight" || event.key === "Tab") {
              event.preventDefault();
              onLeave();
            }
          }}>
          <SourceIcon kind={entry.kind} size={16} />
          <span>{entry.name}</span>
        </button>
      ))}
    </div>
  );
}

export function Row({ row, index, highlighted, showSource, onHover, onPick, onStar }: {
  row: PickerRow; index: number; highlighted: boolean; showSource: boolean;
  onHover: () => void; onPick: () => void; onStar: (() => void) | null;
}) {
  const { msg } = useI18n();
  const mp = msg.modelSetup.picker;
  return (
    <div className={highlighted ? "mp-row is-active" : "mp-row"} role="option" aria-selected={row.current}
      id={`mp-${row.key}`} onMouseMove={onHover} onClick={onPick}>
      <SourceIcon kind={row.source.kind} />
      <span className="mp-name">{row.model.label}</span>
      {showSource && <span className="mp-source">{row.source.name}</span>}
      {row.current && <Check size={14} aria-label={mp.currentAria} />}
      {onStar && (
        <button type="button" className={row.favorite ? "mp-star is-on" : "mp-star"} tabIndex={-1}
          aria-label={row.favorite ? mp.unstarLabel : mp.starLabel} title={row.favorite ? mp.unstarLabel : mp.starLabel}
          onClick={(event) => { event.stopPropagation(); onStar(); }}>
          <Star size={13} aria-hidden />
        </button>
      )}
      {index < 9 && <kbd className="mp-kbd">{MOD}{index + 1}</kbd>}
    </div>
  );
}

export function EffortColumn({ row, current, onPick, onLeave, columnRef }: {
  row: PickerRow; current: string | null; onPick: (effort: string | null) => void; onLeave: () => void;
  columnRef: RefObject<HTMLDivElement | null>;
}) {
  const { ui, msg } = useI18n();
  const mp = msg.modelSetup.picker;
  const levels: (string | null)[] = [null, ...row.model.efforts];
  return (
    <div className="mp-effort" role="group" aria-label={mp.effortLabel} ref={columnRef} data-mp-group>
      <div className="mp-effort-head"><span>{mp.effortLabel}</span><span>{row.model.label}</span></div>
      {levels.map((level) => {
        const checked = row.current && current === level;
        return (
          <button key={level ?? "default"} type="button" className="mp-level" data-mp-level aria-pressed={checked}
            onClick={() => onPick(level)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") moveFocus(event, "[data-mp-level]", 1);
              else if (event.key === "ArrowUp") moveFocus(event, "[data-mp-level]", -1);
              else if (event.key === "ArrowLeft") { event.preventDefault(); onLeave(); }
            }}>
            {effortName(level, ui)}
            {checked && <Check size={14} aria-hidden />}
          </button>
        );
      })}
    </div>
  );
}
