import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, missingModel } from "../api";
import { useI18n } from "../i18n";
import { mergeQa, qaWaiting, submission, type QaAttachment, type QaSelection, type QaSubmission, type QaView } from "../qa";
import { applyLive, idleLive, parseLive, type LiveState } from "./live";

const POLL_MS = 2000;
const STREAM_POLL_MS = 5000;
const EVENTS = ["phase", "draft", "final", "error", "not_live"];

function useLiveAnswers(waiting: string[], onSettled: () => void) {
  const [live, setLive] = useState<Map<string, LiveState>>(new Map());
  const [streaming, setStreaming] = useState<Set<string>>(new Set());
  const settled = useRef(onSettled);
  settled.current = onSettled;
  const key = waiting.join(",");
  useEffect(() => {
    const sources = key ? key.split(",").map((id) => {
      const source = new EventSource(api.qaEventsUrl(id));
      const stop = () => {
        source.close();
        setStreaming((current) => { const next = new Set(current); next.delete(id); return next; });
      };
      setStreaming((current) => new Set(current).add(id));
      for (const kind of EVENTS) {
        source.addEventListener(kind, (message) => {
          const event = parseLive(kind, (message as MessageEvent<string | undefined>).data);
          if (!event) return;
          setLive((current) => new Map(current).set(id, applyLive(current.get(id) ?? idleLive, event)));
          if (event.type === "final" || event.type === "error") { stop(); settled.current(); }
          if (event.type === "not_live") stop();
        });
      }
      source.onerror = stop;
      return source;
    }) : [];
    return () => sources.forEach((source) => source.close());
  }, [key]);
  return { live, streaming };
}

export function useThread(threadId: string | null, ensureThread: () => Promise<string>) {
  const { msg } = useI18n();
  const readErrorFallbackRef = useRef(msg.chat.qa.readErrorFallback);
  readErrorFallbackRef.current = msg.chat.qa.readErrorFallback;
  const [views, setViews] = useState<QaView[]>([]);
  const [loading, setLoading] = useState(threadId !== null);
  const [sending, setSending] = useState(false);
  const [outgoing, setOutgoing] = useState<{
    thread: string | null; text: string; quote: QaSelection | null; attachments: QaAttachment[];
  } | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [modelMissing, setModelMissing] = useState(false);
  const [version, setVersion] = useState(0);
  const pending = useRef<{ thread: string; request: QaSubmission } | null>(null);
  const shown = useRef(threadId);
  shown.current = threadId;
  const busy = useRef(false);
  const mounted = useRef(true);
  const reload = useCallback(() => setVersion((value) => value + 1), []);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => { setViews([]); setLoading(threadId !== null); }, [threadId]);

  const waiting = views.filter(qaWaiting).map((view) => view.question.id);
  const { live, streaming } = useLiveAnswers(waiting, reload);
  const pollMs = waiting.length === 0 ? null : waiting.some((id) => !streaming.has(id)) ? POLL_MS : STREAM_POLL_MS;

  useEffect(() => {
    if (!threadId) return;
    const abort = new AbortController();
    api.qaMessages(threadId, abort.signal).then((rows) => {
      setViews((current) => mergeQa(current, rows));
      setReadError(null);
    }, (cause: unknown) => {
      if (!abort.signal.aborted) setReadError(cause instanceof Error ? cause.message : readErrorFallbackRef.current);
    }).finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [threadId, version]);

  useEffect(() => {
    if (pollMs === null) return;
    const timer = window.setTimeout(reload, pollMs);
    return () => window.clearTimeout(timer);
  }, [pollMs, views, reload]);

  const send = async (text: string, selected: QaSelection | null, attachments: QaAttachment[] = []): Promise<boolean> => {
    if (busy.current) return false;
    busy.current = true;
    setSending(true);
    const echo = { thread: threadId, text: text.trim(), quote: selected, attachments };
    setOutgoing(echo);
    setSendError(null);
    setModelMissing(false);
    try {
      const target = threadId ?? await ensureThread();
      if (target !== threadId) setOutgoing({ ...echo, thread: target });
      const previous = pending.current?.thread === target ? pending.current.request : null;
      const request = submission(text, selected, previous, attachments);
      pending.current = { thread: target, request };
      const view = await api.ask(target, request);
      if (!mounted.current) return false;
      pending.current = null;
      if (view.thread_id === shown.current || shown.current === null) setViews((current) => mergeQa(current, [view]));
      return true;
    } catch (cause) {
      if (!mounted.current) return false;
      if (missingModel(cause) !== null) {
        setSendError(msg.chat.qa.askModelMissing);
        setModelMissing(true);
      } else {
        const rejected = cause instanceof ApiError && cause.status >= 400 && cause.status < 500;
        setSendError(
          (cause instanceof Error ? cause.message : msg.chat.qa.askUnconfirmed) +
          (rejected ? "" : msg.chat.qa.askRetrySameRequestSuffix),
        );
      }
      return false;
    } finally {
      busy.current = false;
      if (mounted.current) {
        setSending(false);
        setOutgoing(null);
      }
    }
  };
  return {
    views, live, loading, sending, modelMissing, error: sendError ?? readError, reload, send,
    outgoing: outgoing?.thread === threadId ? outgoing : null,
  };
}
