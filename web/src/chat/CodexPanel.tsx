import { MessageSquarePlus } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import { useI18n } from "../i18n";
import type { QaAttachment, QaScope, QaSelection } from "../qa";
import { readPref, writePref } from "../prefs";
import { useToast } from "../ui";
import type { AnswerersView } from "../modelPicker";
import { Composer } from "./Composer";
import { ModelPicker } from "./ModelPicker";
import { codexAccept, codexAttachments, readCodexAttachment, type CodexItem, type CodexModel, type CodexSnapshot } from "./codexTypes";

const INITIAL: CodexSnapshot = { items: [], running: false, can_control: false, status: "idle", notice: null, approvals: [] };

type Recent = { id: string; title: string };

function recentSessions(key: string): Recent[] {
  const value: unknown = readPref<unknown>(key, []);
  return Array.isArray(value) ? value.filter((item): item is Recent =>
    typeof item?.id === "string" && /^[a-f0-9]{32}$/.test(item.id) && typeof item.title === "string") : [];
}

function EventItem({ item }: { item: CodexItem }) {
  const { msg } = useI18n();
  const kinds = msg.chat.codex.itemKinds as Record<string, string>;
  const statuses = msg.chat.codex.itemStatuses as Record<string, string>;
  if (item.kind === "userMessage") return <div className="chat-user">{item.text}</div>;
  if (item.kind === "agentMessage") return <div className="chat-answer codex-text">{item.text}</div>;
  return (
    <details className="codex-event" open={item.kind === "plan" ? true : undefined}>
      <summary>{kinds[item.kind] ?? item.kind}{item.status && statuses[item.status] ? ` · ${statuses[item.status]}` : ""}</summary>
      {item.text && <pre>{item.text}</pre>}
    </details>
  );
}

export function CodexPanel({ scope, quote, onClearQuote, scopeSwitch, switchMode }: {
  scope: QaScope; quote: QaSelection | null; onClearQuote: (() => void) | null;
  scopeSwitch?: ReactNode; switchMode: ReactNode;
}) {
  const { ui, msg } = useI18n();
  const c = msg.chat.codex;
  const noModelsRef = useRef(c.noModelsError);
  noModelsRef.current = c.noModelsError;
  const connectFallbackRef = useRef(c.connectErrorFallback);
  connectFallbackRef.current = c.connectErrorFallback;
  const scopeKey = scope.scope === "canvas" ? `canvas:${scope.canvasId}` : scope.scope;
  const key = `codex:sessions:${scopeKey}`;
  const currentKey = `codex:current:${scopeKey}`;
  const [recent, setRecent] = useState(() => recentSessions(key));
  const [session, setSession] = useState<string | null>(() => {
    const saved = readPref<string | null>(currentKey, null);
    return saved === "" ? null : recent.find((entry) => entry.id === saved)?.id ?? recent[0]?.id ?? null;
  });
  const [view, setView] = useState(INITIAL);
  const [models, setModels] = useState<CodexModel[]>([]);
  const [modelId, setModel] = useState("");
  const [selectedEffort, setEffort] = useState("");
  const [draft, setDraft] = useState("");
  const [attachments, setAttachments] = useState<QaAttachment[]>([]);
  const [working, setWorking] = useState(false);
  const [readError, setReadError] = useState<string | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [reloadCatalog, setReloadCatalog] = useState(0);
  const [loading, setLoading] = useState(Boolean(session));
  const currentDraft = useRef(draft);
  const pending = useRef(false);
  const sessionRef = useRef(session);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const toast = useToast();
  const model = models.find((item) => item.id === modelId) ?? models.find((item) => item.default) ?? models[0];
  const effort = model?.efforts.includes(selectedEffort) ? selectedEffort :
    (model?.efforts.find((entry) => entry === model.effort) ?? model?.efforts[0] ?? null);

  useEffect(() => {
    let disposed = false;
    setCatalogError(null);
    void api.codexModels().then((entries) => {
      if (disposed) return;
      setModels(entries);
      if (!entries.length) setCatalogError(noModelsRef.current);
    }).catch((error: unknown) => {
      if (!disposed) setCatalogError(message(error, connectFallbackRef.current));
    });
    return () => { disposed = true; };
  }, [reloadCatalog]);

  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const next = await api.codexSession(session, controller.signal);
        if (controller.signal.aborted || sessionRef.current !== session) return;
        setView(next);
        setReadError(null);
        setLoading(false);
        timer = setTimeout(load, next.running ? 450 : 1500);
      } catch (error) {
        if (controller.signal.aborted || sessionRef.current !== session) return;
        setReadError(message(error, connectFallbackRef.current));
        setLoading(false);
        if (!(error instanceof ApiError && error.status === 404)) timer = setTimeout(load, 2000);
      }
    };
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [session]);

  const tail = view.items.at(-1);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [tail?.id, tail?.text.length]);
  useEffect(() => { if (quote) input.current?.focus(); }, [quote]);

  function choose(id: string | null, loading = Boolean(id)) {
    writePref(currentKey, id ?? "");
    sessionRef.current = id;
    setSession(id);
    setView(INITIAL);
    setReadError(null);
    setLoading(loading);
  }

  async function submit() {
    const text = draft.trim();
    if (!text || !model || pending.current || loading || readError || (view.running && !view.can_control)) return;
    if (view.running && (attachments.length || quote)) {
      toast(c.steerAttachmentNotice);
      return;
    }
    pending.current = true;
    setWorking(true);
    try {
      const id = sessionRef.current ?? (await api.createCodexSession()).id;
      if (view.running) {
        await api.steerCodexTurn(id, text);
      } else {
        if (!sessionRef.current) {
          choose(id, false);
          const next = [{ id, title: text.slice(0, 60) }, ...recent].slice(0, 30);
          setRecent(next);
          writePref(key, next);
        }
        const snapshot = await api.startCodexTurn({
          session_id: id, text, model: model.id, effort,
          paper_id: scope.scope === "paper" ? scope.paperId : null,
          page: quote?.page ?? null, selection: quote?.text ?? null,
          attachments: codexAttachments(attachments),
        });
        setView(snapshot);
        setAttachments([]);
        if (quote) onClearQuote?.();
      }
      if (currentDraft.current.trim() === text) setDraft("");
    } catch (error) {
      toast(message(error, c.connectErrorFallback));
    } finally {
      pending.current = false;
      setWorking(false);
    }
  }

  async function control(action: (id: string) => Promise<void>) {
    if (!session) return;
    try {
      await action(session);
    } catch (error) {
      toast(message(error, c.connectErrorFallback));
    }
  }

  return (
    <div className="chat codex-panel">
      <div className="chat-head">
        {scopeSwitch}
        <select className="chat-title" value={session ?? ""} aria-label={c.sessionSelectAria} disabled={working} onChange={(event) => choose(event.target.value || null)}>
          <option value="">{c.newSessionOption}</option>
          {recent.map((entry) => <option key={entry.id} value={entry.id}>{entry.title}</option>)}
        </select>
        <button className="ghost iconbtn" aria-label={c.newSessionBtn} title={c.newSessionBtn} disabled={working || !session} onClick={() => choose(null)}>
          <MessageSquarePlus size={15} aria-hidden />
        </button>
        {switchMode}
      </div>
      <div className="chat-scroll">
        <div className="chat-stream">
          {!loading && !view.items.length && !view.running && !readError && (
            <div className="chat-empty"><h3>{c.emptyTitle}</h3><p>{c.emptyDesc}</p></div>
          )}
          {loading && <div className="tag" role="status">{c.loadingSession}</div>}
          {view.items.map((item) => <EventItem key={item.id} item={item} />)}
          {view.running && <div className="tag" role="status">{view.status === "starting" ? c.statusStarting : c.statusRunning}</div>}
          {view.status === "interrupted" && <div className="tag" role="status">{c.statusInterrupted}</div>}
          {view.approvals.map((approval) => (
            <div className="chat-system codex-approval" key={approval.id}>
              <strong>{approval.allow ? c.approvalModifyTitle : c.approvalPermissionTitle}</strong>
              {approval.detail && <pre>{approval.detail}</pre>}
              <div>
                {approval.allow && <button className="chat-retry-btn" onClick={() => void control((id) => api.decideCodexApproval(id, approval.id, true))}>{c.approvalAllowOnce}</button>}
                <button className="chat-retry-btn" onClick={() => void control((id) => api.decideCodexApproval(id, approval.id, false))}>{c.approvalDeny}</button>
              </div>
            </div>
          ))}
          {(readError || view.notice) && <div className="chat-system" role="alert">{readError ?? view.notice}</div>}
          {catalogError && <div className="chat-system" role="alert">{catalogError}<button className="chat-retry-btn" onClick={() => setReloadCatalog((value) => value + 1)}>{c.retryCatalogBtn}</button></div>}
          <div ref={end} />
        </div>
      </div>
      <Composer draft={draft} onDraft={(value) => { currentDraft.current = value; setDraft(value); }} onSend={() => void submit()}
        sending={working} sendDisabled={!model || loading || Boolean(readError) || (view.running && !view.can_control)}
        quote={quote} onClearQuote={onClearQuote} attachments={attachments} onAttachments={setAttachments}
        inputRef={input} readAttachment={(file) => readCodexAttachment(file, model?.images ?? false, ui)} acceptFiles={codexAccept(model?.images ?? false)}
        onStop={view.can_control ? () => void control(api.stopCodexTurn) : undefined}
        placeholder={view.running ? c.placeholderSteer : c.placeholderNew}
        note={scope.scope === "paper" ? c.notePaper : c.noteGeneral}
        controls={<ModelPicker view={codexPickerView(models, model, effort)} label={c.modelLabel} disabled={!model || view.running || working}
          onChoose={async (choice) => { setModel(choice.model ?? ""); setEffort(choice.effort ?? ""); }} />} />
    </div>
  );
}

function codexPickerView(models: CodexModel[], model: CodexModel | undefined, effort: string | null): AnswerersView | null {
  if (!model) return null;
  return {
    sources: [{
      id: "agent:codex", kind: "agent", name: "Codex", protocol: null, custom_model: false,
      default_model: models.find((entry) => entry.default)?.id ?? model.id,
      models: models.map((entry) => ({ id: entry.id, label: entry.label, efforts: entry.efforts })),
    }],
    current: { source: "agent:codex", model: model.id, effort: effort === model.effort ? null : effort },
    favorites: [],
  };
}

function message(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}
