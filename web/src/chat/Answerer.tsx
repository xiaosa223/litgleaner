import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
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
  const toast = useToast();
  const { view, setView, reload, failed } = answerers;
  if (!view && failed) {
    return (
      <button type="button" className="mp-chip" onClick={() => void reload()} title="读取模型列表失败，点击重试">
        重新读取模型
      </button>
    );
  }
  const choose = async (choice: Choice) => {
    try {
      const next = await api.selectAnswerer(choice);
      setView(next);
      const chip = chipText(next);
      toast(`已切换为 ${[chip.source, chip.model].filter(Boolean).join(" · ")}${choice.effort ? ` · 思考${effortName(choice.effort)}` : ""}`);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "切换失败");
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
      toast(cause instanceof Error ? cause.message : "收藏没有保存");
    }
  };
  return (
    <ModelPicker view={view} label="回答模型" placeholder="读取模型…" onChoose={choose} onFavorites={favorites}
      onOpen={() => void reload()} onManage={() => navigate(paths.settings)} />
  );
}
