import { Check, FileText, Image as ImageIcon, MessageSquarePlus, MessagesSquare, PenLine, RotateCcw, X } from "lucide-react";
import { Activity, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { useModelSetup } from "../ModelSetup";
import { qaStatus, type QaAttachment, type QaCitation, type QaScope, type QaSelection, type QaView } from "../qa";
import { useToast } from "../ui";
import { Wait } from "../Wait";
import { Answer } from "./Answer";
import { AnswererPicker, useAnswerer } from "./Answerer";
import { Composer } from "./Composer";
import { CodexPanel } from "./CodexPanel";
import { LiveAnswer } from "./LiveAnswer";
import { idleLive, type LiveState } from "./live";
import { useThread } from "./useThread";
import type { useThreads } from "./useThreads";
import "./chat.css";

const SUGGESTIONS: Record<QaScope["scope"], string[]> = {
  paper: ["这篇论文解决了什么问题？", "方法和已有做法的关键区别在哪？", "实验结论有哪些局限？"],
  library: ["我读过的论文里，哪些用了对比学习？", "比较我文库里几种方法的优缺点", "我的笔记里提到过哪些没解决的问题？"],
};

function UserMessage({ text, quote, attachments }: {
  text: string; quote: QaSelection | null; attachments: { name: string; kind: "text" | "image" }[];
}) {
  return (
    <div className="chat-user">
      {quote && <div className="chat-user-quote">“{quote.text}”{quote.page !== null && ` · 第 ${quote.page + 1} 页`}</div>}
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
  const { question, answer, state } = view;
  const quote = question.selection ? { text: question.selection, page: question.page } : null;
  return (
    <section className="chat-turn" aria-label="一问一答">
      <UserMessage text={question.text} quote={quote} attachments={question.attachments ?? []} />
      {answer ? (
        <div>
          <Answer answer={answer} paperId={paperId} onJump={onJump} />
          <div className="chat-answer-foot">
            <span>{answer.model} · {answer.statements.some((s) => s.citations.length) ? "引文已核验" : "没有可核验的原文引用"}</span>
            {onSave && <button disabled={saved} onClick={onSave}>{saved ? "已存为笔记" : "存为笔记"}</button>}
          </div>
        </div>
      ) : state === "failed" || state === "configuration_required" || state === "budget_exceeded" ? (
        <div className="chat-system" role="status">
          <span>{live.ended === "error" && live.error ? live.error : qaStatus(view)}</span>
          {state === "failed" && (
            <button type="button" className="chat-retry-btn" disabled={sending} onClick={onRetry}>
              <RotateCcw size={12} aria-hidden />重新提问
            </button>
          )}
        </div>
      ) : (
        <LiveAnswer live={live} answerer={answerer} fallback={qaStatus(view)} />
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
  const answerer = useAnswerer();
  const key = "litgleaner:codex:mode";
  const [mode, setMode] = useState(() => localStorage.getItem(key));
  useEffect(() => {
    const sync = () => setMode(localStorage.getItem(key));
    window.addEventListener(key, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(key, sync);
      window.removeEventListener("storage", sync);
    };
  }, [key]);
  const ready = answerer.view?.agents.some((agent) => agent.id === "codex" && agent.installed && agent.enabled);
  const toggle = (next: boolean) => {
    const value = next ? "codex" : "question";
    setMode(value);
    localStorage.setItem(key, value);
    window.dispatchEvent(new Event(key));
  };
  const native = Boolean(ready && (mode === "codex" || (mode === null && answerer.view?.selected === "codex")));
  const switchMode = ready ? (
    <button className="ghost sm codex-mode" type="button" onClick={() => toggle(!native)}>
      {native ? "问答" : "Codex"}
    </button>
  ) : null;
  return (
    <>
      {ready && <Activity mode={native ? "visible" : "hidden"}>
        <CodexPanel key={props.scope.scope} scope={props.scope} quote={props.quote} onClearQuote={props.onClearQuote}
          scopeSwitch={props.scopeSwitch} switchMode={switchMode} />
      </Activity>}
      <Activity mode={native ? "hidden" : "visible"}>
        <VerifiedChat {...props} answerer={answerer} switchMode={switchMode} />
      </Activity>
    </>
  );
}

function VerifiedChat({ scope, threads, quote, onClearQuote, onJump, onAnswered, savedQuestions = [], onSaved, showThreads, composer, materials, suggestions, scopeSwitch, answerer, switchMode }: ChatProps & { answerer: ReturnType<typeof useAnswerer>; switchMode: ReactNode }) {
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
      toast("已存为笔记，保留问题、回答及原文出处");
    } catch (cause) { toast(cause instanceof Error ? cause.message : "保存失败"); }
  };
  const title = threads.threads.find((item) => item.id === threads.current)?.title || "新对话";
  useEffect(() => setRenaming(false), [threads.current]);
  const commitRename = async () => {
    const next = titleDraft.trim();
    if (!threads.current || !next) { setRenaming(false); return; }
    try {
      await threads.rename(threads.current, next);
      setRenaming(false);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "修改标题失败");
    }
  };

  return (
    <div className="chat">
      <div className="chat-head">
        {scopeSwitch ?? <span className="tag">{scope.scope === "paper" ? "本文" : "全库"}</span>}
        {renaming && threads.current ? (
          <>
            <input className="field" style={{ flex: 1, minWidth: 120 }} aria-label="会话标题" autoFocus maxLength={120} value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") void commitRename(); if (e.key === "Escape") setRenaming(false); }} />
            <button className="ghost iconbtn" title="保存标题" aria-label="保存标题" onClick={() => void commitRename()}><Check size={15} aria-hidden /></button>
            <button className="ghost iconbtn" title="取消修改" aria-label="取消修改" onClick={() => setRenaming(false)}><X size={15} aria-hidden /></button>
          </>
        ) : showThreads ? (
          <>
            <select className="chat-title" aria-label="切换会话" value={threads.current ?? ""} onChange={(event) => threads.select(event.target.value || null)}>
              {threads.current === null && <option value="">新对话</option>}
              {threads.threads.map((item) => <option key={item.id} value={item.id}>{item.title || "新对话"}</option>)}
            </select>
            {threads.current && (
              <button className="ghost iconbtn" title="修改会话标题" aria-label="修改会话标题" onClick={() => { setTitleDraft(title); setRenaming(true); }}>
                <PenLine size={14} aria-hidden />
              </button>
            )}
          </>
        ) : <span className="chat-title">{title}</span>}
        {showThreads && !renaming && <button className="ghost iconbtn" title="新对话" aria-label="新对话" onClick={threads.startNew}><MessageSquarePlus size={15} aria-hidden /></button>}
        {!renaming && <AnswererPicker view={answerer.view} onView={answerer.setView} />}
        {!renaming && switchMode}
      </div>
      <div className="chat-scroll">
        <div className="chat-stream">
          {loading && <div className="tag"><Wait>正在读取对话…</Wait></div>}
          {!loading && views.length === 0 && !outgoing && (
            <div className="chat-empty">
              <MessagesSquare size={20} aria-hidden />
              <h3>{scope.scope === "paper" ? "问这篇论文" : "问你的文库"}</h3>
              <p>{scope.scope === "paper"
                ? "选中原文再提问会带上这段；回答附原文页码，没有依据的部分标为模型推断。"
                : "回答只引用你文库里的论文原文和你自己的笔记，每条引文都会核对；找不到依据时会直接说证据不足。"}</p>
              <div className="chat-suggest">{(suggestions ?? SUGGESTIONS[scope.scope]).map((text) => <button key={text} onClick={() => { setDraft(text); input.current?.focus(); }}>{text}</button>)}</div>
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
          {outgoing && <section className="chat-turn chat-pending" aria-label="正在提交的问题">
            <UserMessage {...outgoing} />
            <div className="tag" role="status">正在提交…</div>
          </section>}
          {error && <div className="chat-system" role="alert">{error}</div>}
          <div ref={end} />
        </div>
      </div>
      <Composer draft={draft} onDraft={setDraft} onSend={() => void ask()} sending={sending} quote={quote} onClearQuote={onClearQuote}
        attachments={attachments} onAttachments={setAttachments}
        placeholder={quote ? "针对这段提问" : scope.scope === "paper" ? "针对整篇提问" : "问你读过的论文"} inputRef={input}
        note="提问会使用模型额度；草稿未经核验，以核验后的回答为准。" />
    </div>
  );
}
