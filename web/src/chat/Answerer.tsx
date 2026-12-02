import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { chipText, effortName, type AnswerersView, type Choice, type FavoriteRef } from "../modelPicker";
import { navigate, paths } from "../router";
import { useToast } from "../ui";
import { ModelPicker } from "./ModelPicker";

export function useAnswerers() {
  const [view, setView] = useState<AnswerersView | null>(null);
  const [failed, setFailed] = useState(false);
  const reload = useCallback(() => api.answerers().then(
    (next) => { setView(next); setFailed(false); },
    () => setFailed(true),
  ), []);
  useEffect(() => { void reload(); }, [reload]);
  const name = view ? view.sources.find((source) => source.id === view.current.source)?.name ?? null : null;
  return { view, setView, name, reload, failed };
}

export function AnswererChip({ answerers }: { answerers: ReturnType<typeof useAnswerers> }) {
  const { ui, msg, t } = useI18n();
  const a = msg.chat.answerer;
  const toast = useToast();
  const { view, setView, reload, failed } = answerers;
  if (!view && failed) {
    return (
      <button type="button" className="mp-chip" onClick={() => void reload()} title={a.reloadTitle}>
        {a.reloadBtn}
      </button>
    );
  }
  const choose = async (choice: Choice) => {
    try {
      const next = await api.selectAnswerer(choice);
      setView(next);
      const chip = chipText(next, ui);
      toast(t(a.switchedToast, {
        model: [chip.source, chip.model].filter(Boolean).join(" · "),
        effort: choice.effort ? t(a.effortSuffix, { effort: effortName(choice.effort, ui) }) : "",
      }));
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : a.switchFailed);
      throw cause;
    }
  };
  const favorites = async (next: FavoriteRef[]) => {
    if (!view) return;
    setView({ ...view, favorites: next });
    try {
      setView(await api.saveAnswererFavorites(next));
    } catch (cause) {
      setView(view);
      toast(cause instanceof Error ? cause.message : a.favoriteSaveFailed);
    }
  };
  return (
    <ModelPicker view={view} label={a.pickerLabel} placeholder={a.pickerPlaceholder} onChoose={choose} onFavorites={favorites}
      onOpen={() => void reload()} onManage={() => navigate(paths.settings)} />
  );
}
