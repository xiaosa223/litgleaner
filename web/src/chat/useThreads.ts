import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { QaScope, QaThread } from "../qa";

type Choice = string | null | undefined;

export function useThreads(scope: QaScope) {
  const { msg } = useI18n();
  const readFailedRef = useRef(msg.chat.qa.threadsReadFailed);
  readFailedRef.current = msg.chat.qa.threadsReadFailed;
  const key = scope.scope === "paper" ? `paper:${scope.paperId}` : scope.scope === "canvas" ? `canvas:${scope.canvasId}` : "library";
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const sequence = useRef(0);
  const [threads, setThreads] = useState<QaThread[]>([]);
  const [chosen, setChosen] = useState<Choice>(undefined);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => {
    const request = ++sequence.current;
    api.qaThreads(scopeRef.current).then((list) => {
      if (request !== sequence.current) return;
      setThreads(list);
      setError(null);
      setChosen((selected) => (selected === undefined ? list[0]?.id ?? null : selected));
    }, (cause: unknown) => {
      if (request === sequence.current) setError(cause instanceof Error ? cause.message : readFailedRef.current);
    }).finally(() => { if (request === sequence.current) setLoaded(true); });
  }, [key]);
  useEffect(() => { setChosen(undefined); setThreads([]); setLoaded(false); reload(); }, [reload]);
  const ensure = useCallback(async () => {
    const created = await api.createQaThread(scopeRef.current);
    setThreads((list) => [created, ...list.filter((item) => item.id !== created.id)]);
    setChosen(created.id);
    return created.id;
  }, [key]);
  const rename = useCallback(async (id: string, title: string) => {
    const renamed = await api.renameQaThread(id, title);
    setThreads((list) => list.map((item) => (item.id === id ? renamed : item)));
  }, []);
  return {
    threads, current: chosen ?? null, select: (id: string | null) => setChosen(id), startNew: () => setChosen(null),
    ensure, rename, reload, loaded, error,
  };
}
