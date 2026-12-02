import { Check, FileText, Image as ImageIcon, MessageSquarePlus, MessagesSquare, PenLine, RotateCcw, X } from "lucide-react";
import { Activity, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import { usePref } from "../prefs";
import { qaStatus, type QaAttachment, type QaCitation, type QaScope, type QaSelection, type QaView } from "../qa";
import { useToast } from "../ui";
import { Wait } from "../Wait";
import { Answer } from "./Answer";
import { AnswererChip, useAnswerers } from "./Answerer";
import { Composer } from "./Composer";
import { CodexPanel } from "./CodexPanel";
import { LiveAnswer } from "./LiveAnswer";
import { idleLive, type LiveState } from "./live";
import { useThread } from "./useThread";
import type { useThreads } from "./useThreads";
import "./chat.css";

function UserMessage({ text, quote, attachments }: {
  text: string; quote: QaSelection | null; attachments: { name: string; kind: "text" | "image" }[];
}) {
  const { ui, msg, t } = useI18n();
  return (
    <div className="chat-user">
      {quote && (
        <div className="chat-user-quote">
          {ui === "en" ? `"${quote.text}"` : `“${quote.text}”`}
          {quote.page !== null && t(msg.chat.composer.quotePageSuffix, { n: quote.page + 1 })}
        </div>
      )}
      {attachments.length > 0 && (
        <div className="chat-user-attachments">
          {attachments.map((item, idx) => (
            <span className="chat-user-attachment" key={`${item.name}-${idx}`}>
              {item.kind === "image" ? <ImageIcon size={12} aria-hidden /> : <FileText size={12} aria-hidden />}
              <span>{item.name}</span>
            </span>
          ))}
        </div>
      )}
      {text}
    </div>
  );
}

function Turn({ view, live, answerer, paperId, onJump, saved, onSave, onRetry, sending }: {
  view: QaView; live: LiveState; answerer: string | null; paperId: string | null;
  onJump: ((citation: QaCitation) => void) | null; saved: boolean; onSave: (() => void) | null;
  onRetry: () => void; sending: boolean;
}) {
  const { ui, msg } = useI18n();
  const v = msg.chat.view;
  const { question, answer, state } = view;
  const quote = question.selection ? { text: question.selection, page: question.page } : null;
  return (
    <section className="chat-turn" aria-label={v.turnAria}>
      <UserMessage text={question.text} quote={quote} attachments={question.attachments ?? []} />
      {answer ? (
        <div>
          <Answer answer={answer} paperId={paperId} onJump={onJump} />
          <div className="chat-answer-foot">
            <span>{answer.model} · {answer.statements.some((s) => s.citations.length) ? v.citationsVerified : v.noCitations}</span>
            {onSave && <button disabled={saved} onClick={onSave}>{saved ? v.savedBtn : v.saveBtn}</button>}
          </div>
        </div>
      ) : state === "failed" || state === "configuration_required" || state === "budget_exceeded" ? (
        <div className="chat-system" role="status">
          <span>{live.ended === "error" && live.error ? live.error : qaStatus(view, ui)}</span>
          {state === "failed" && (
            <button type="button" className="chat-retry-btn" disabled={sending} onClick={onRetry}>
              <RotateCcw size={12} aria-hidden />{v.retryAskBtn}
            </button>
          )}
        </div>
      ) : (
        <LiveAnswer live={live} answerer={answerer} fallback={qaStatus(view, ui)} />
      )}
    </section>
  );
}

interface ChatProps {
  scope: QaScope; threads: ReturnType<typeof useThreads>; quote: QaSelection | null; onClearQuote: (() => void) | null;
  onJump: ((citation: QaCitation) => void) | null; onAnswered?: () => void; savedQuestions?: string[];
  onSaved?: () => void; showThreads: boolean;
  suggestions?: readonly string[]; scopeSwitch?: ReactNode;
  composer?: { draft: string; setDraft: (draft: string) => void };
  materials?: (insert: (text: string) => void) => ReactNode;
}

export function ChatView(props: ChatProps) {
  const { msg } = useI18n();
  const answerer = useAnswerers();
  const [mode, setMode] = usePref<"codex" | "question" | null>("codex:mode", null);
  const ready = answerer.view?.sources.some((source) => source.id === "agent:codex");
  const toggle = (next: boolean) => setMode(next ? "codex" : "question");
  const native = Boolean(ready && (mode === "codex" || (mode === null && answerer.view?.current.source === "agent:codex")));
  const switchMode = ready ? (
    <button className="ghost sm codex-mode" type="button" onClick={() => toggle(!native)}>
      {native ? msg.chat.view.modeQa : msg.chat.view.modeCodex}
    </button>
  ) : null;
  return (
    <>
      {ready && <Activity mode={native ? "visible" : "hidden"}>
        <CodexPanel key={props.scope.scope === "canvas" ? `canvas:${props.scope.canvasId}` : props.scope.scope} scope={props.scope} quote={props.quote} onClearQuote={props.onClearQuote}
          scopeSwitch={props.scopeSwitch} switchMode={switchMode} />
      </Activity>}
      <Activity mode={native ? "hidden" : "visible"}>
        <VerifiedChat {...props} answerer={answerer} switchMode={switchMode} />
      </Activity>
    </>
  );
}

function VerifiedChat({ scope, threads, quote, onClearQuote, onJump, onAnswered, savedQuestions = [], onSaved, showThreads, composer, materials, suggestions, scopeSwitch, answerer, switchMode }: ChatProps & { answerer: ReturnType<typeof useAnswerers>; switchMode: ReactNode }) {
  const { msg } = useI18n();
  const v = msg.chat.view;
  const s = msg.chat.suggestions;
  const defaultSuggestions: Record<QaScope["scope"], string[]> = {
    paper: [s.paper1, s.paper2, s.paper3],
    library: [s.library1, s.library2, s.library3],
    canvas: [s.canvas1, s.canvas2, s.canvas3],
  };
  const paperId = scope.scope === "paper" ? scope.paperId : null;
  const { views, live, loading, sending, outgoing, modelMissing, error, reload, send } = useThread(threads.current, threads.ensure);
  const [localDraft, setLocalDraft] = useState("");
  const { draft, setDraft } = composer ?? { draft: localDraft, setDraft: setLocalDraft };
  const latestDraft = useRef(draft);
  latestDraft.current = draft;
  const [attachments, setAttachments] = useState<QaAttachment[]>([]);
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [renaming, setRenaming] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const toast = useToast();
  const requireModel = useModelSetup();
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const answered = views.filter((view) => view.answer).length;
  const draftLength = [...live.values()].reduce((sum, state) => sum + state.draft.join("").length, 0);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [views.length, answered, draftLength, outgoing]);
  useEffect(() => { if (answered && onAnswered) onAnswered(); }, [answered, onAnswered]);
  useEffect(() => { if (quote) input.current?.focus(); }, [quote]);
  const lastState = views[views.length - 1]?.state;
  const prompted = useRef(false);
  useEffect(() => {
    if (lastState !== "configuration_required") prompted.current = false;
    else if (!prompted.current) { prompted.current = true; requireModel("ask", reload); }
  }, [lastState, requireModel, reload]);

  const ask = async () => {
    if (!draft.trim() || sending) return;
    const sentQuote = quote;
    const sent = draft;
    const sentAttachments = attachments;
    if (await send(sent, sentQuote, sentAttachments)) {
      if (latestDraft.current === sent) setDraft("");
      setAttachments([]);
      if (onClearQuote && sentQuote) onClearQuote();
      threads.reload();
    }
  };
  const retry = async (view: QaView) => {
    if (sending) return;
    const { text, selection, page, attachments: prevAttachments } = view.question;
    const sel = selection ? { text: selection, page } : null;
    const reusable = (prevAttachments ?? []).filter((a): a is QaAttachment => a.kind === "text" && typeof a.content === "string" && a.content.length > 0);
    if (await send(text, sel, reusable)) {
      threads.reload();
    }
  };
  const askRef = useRef(ask);
  askRef.current = ask;
  useEffect(() => { if (modelMissing) requireModel("ask", () => void askRef.current()); }, [modelMissing, requireModel]);
  const save = async (id: string) => {
    try {
      await api.saveQa(id);
      setSaved((current) => new Set(current).add(id));
      onSaved?.();
      toast(v.savedToast);
    } catch (cause) { toast(cause instanceof Error ? cause.message : v.saveFailedToast); }
  };
  const title = threads.threads.find((item) => item.id === threads.current)?.title || v.newThreadTitle;
  useEffect(() => setRenaming(false), [threads.current]);
  const commitRename = async () => {
    const next = titleDraft.trim();
    if (!threads.current || !next) { setRenaming(false); return; }
    try {
      await threads.rename(threads.current, next);
      setRenaming(false);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : v.renameFailedToast);
    }
  };

  return (
    <div className="chat">
      <div className="chat-head">
        {scopeSwitch ?? <span className="tag">{scope.scope === "paper" ? v.scopePaper : scope.scope === "canvas" ? msg.canvas.scopeCanvas : msg.canvas.scopeLibrary}</span>}
        {renaming && threads.current ? (
          <>
            <input className="field" style={{ flex: 1, minWidth: 120 }} aria-label={v.threadTitleAria} autoFocus maxLength={120} value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") void commitRename(); if (e.key === "Escape") setRenaming(false); }} />
            <button className="ghost iconbtn" title={v.saveTitleBtn} aria-label={v.saveTitleBtn} onClick={() => void commitRename()}><Check size={15} aria-hidden /></button>
            <button className="ghost iconbtn" title={v.cancelRenameBtn} aria-label={v.cancelRenameBtn} onClick={() => setRenaming(false)}><X size={15} aria-hidden /></button>
          </>
        ) : showThreads ? (
          <>
            <select className="chat-title" aria-label={v.switchThreadAria} value={threads.current ?? ""} onChange={(event) => threads.select(event.target.value || null)}>
              {threads.current === null && <option value="">{v.newThreadTitle}</option>}
              {threads.threads.map((item) => <option key={item.id} value={item.id}>{item.title || v.newThreadTitle}</option>)}
            </select>
            {threads.current && (
              <button className="ghost iconbtn" title={v.renameThreadBtn} aria-label={v.renameThreadBtn} onClick={() => { setTitleDraft(title); setRenaming(true); }}>
                <PenLine size={14} aria-hidden />
              </button>
            )}
          </>
        ) : <span className="chat-title">{title}</span>}
        {showThreads && !renaming && <button className="ghost iconbtn" title={v.newThreadBtn} aria-label={v.newThreadBtn} onClick={threads.startNew}><MessageSquarePlus size={15} aria-hidden /></button>}
        {!renaming && switchMode}
      </div>
      <div className="chat-scroll">
        <div className="chat-stream">
          {loading && <div className="tag"><Wait>{v.loadingThread}</Wait></div>}
          {!loading && views.length === 0 && !outgoing && (
            <div className="chat-empty">
              <MessagesSquare size={20} aria-hidden />
              <h3>{scope.scope === "paper" ? v.emptyPaperTitle : scope.scope === "canvas" ? v.emptyCanvasTitle : v.emptyLibraryTitle}</h3>
              <p>{scope.scope === "paper"
                ? v.emptyPaperDesc
                : scope.scope === "canvas"
                  ? v.emptyCanvasDesc
                  : v.emptyLibraryDesc}</p>
              <div className="chat-suggest">{(suggestions ?? defaultSuggestions[scope.scope]).map((text) => <button key={text} onClick={() => { setDraft(text); input.current?.focus(); }}>{text}</button>)}</div>
            </div>
          )}
          {!outgoing && materials?.(text => {
            setDraft([draft.trim(), text].filter(Boolean).join("\n").slice(0, 4000));
            input.current?.focus();
          })}
          {views.map((view) => (
            <Turn key={view.question.id} view={view} live={live.get(view.question.id) ?? idleLive} answerer={answerer.name} paperId={paperId}
              onJump={onJump} saved={saved.has(view.question.id) || savedQuestions.includes(view.question.id)}
              onSave={scope.scope === "paper" ? () => void save(view.question.id) : null}
              onRetry={() => void retry(view)} sending={sending} />
          ))}
          {outgoing && <section className="chat-turn chat-pending" aria-label={v.submittingAria}>
            <UserMessage {...outgoing} />
            <div className="tag" role="status">{v.submittingStatus}</div>
          </section>}
          {error && <div className="chat-system" role="alert">{error}</div>}
          <div ref={end} />
        </div>
      </div>
      <Composer draft={draft} onDraft={setDraft} onSend={() => void ask()} sending={sending} quote={quote} onClearQuote={onClearQuote}
        attachments={attachments} onAttachments={setAttachments} controls={<AnswererChip answerers={answerer} />}
        placeholder={quote ? v.placeholderQuote : scope.scope === "paper" ? v.placeholderPaper : scope.scope === "canvas" ? v.placeholderCanvas : v.placeholderLibrary} inputRef={input}
        note={v.composerNote} />
    </div>
  );
}
