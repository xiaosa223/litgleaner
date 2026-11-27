import { MessageSquarePlus } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import type { QaAttachment, QaScope, QaSelection } from "../qa";
import { readPref, writePref } from "../prefs";
import { useToast } from "../ui";
import type { AnswerersView } from "../modelPicker";
import { Composer } from "./Composer";
import { ModelPicker } from "./ModelPicker";
import { codexAccept, codexAttachments, readCodexAttachment, type CodexItem, type CodexModel, type CodexSnapshot } from "./codexTypes";

const ITEM_LABEL: Record<string, string> = {
  plan: "计划", reasoning: "思考摘要", commandExecution: "命令执行",
  mcpToolCall: "工具调用", fileChange: "文件修改", webSearch: "检索", collabAgentToolCall: "子 Agent",
};
const ITEM_STATUS: Record<string, string> = {
  inProgress: "进行中", completed: "完成", failed: "失败", declined: "已拒绝",
};
const INITIAL: CodexSnapshot = { items: [], running: false, can_control: false, status: "idle", notice: null, approvals: [] };

type Recent = { id: string; title: string };

function recentSessions(key: string): Recent[] {
  const value: unknown = readPref<unknown>(key, []);
  return Array.isArray(value) ? value.filter((item): item is Recent =>
    typeof item?.id === "string" && /^[a-f0-9]{32}$/.test(item.id) && typeof item.title === "string") : [];
}

function EventItem({ item }: { item: CodexItem }) {
  if (item.kind === "userMessage") return <div className="chat-user">{item.text}</div>;
  if (item.kind === "agentMessage") return <div className="chat-answer codex-text">{item.text}</div>;
  return (
    <details className="codex-event" open={item.kind === "plan" ? true : undefined}>
      <summary>{ITEM_LABEL[item.kind]}{item.status && ITEM_STATUS[item.status] ? ` · ${ITEM_STATUS[item.status]}` : ""}</summary>
      {item.text && <pre>{item.text}</pre>}
    </details>
  );
}

export function CodexPanel({ scope, quote, onClearQuote, scopeSwitch, switchMode }: {
  scope: QaScope; quote: QaSelection | null; onClearQuote: (() => void) | null;
  scopeSwitch?: ReactNode; switchMode: ReactNode;
}) {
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
      if (!entries.length) setCatalogError("Codex 未返回可选模型，请检查本机配置");
    }).catch((error: unknown) => {
      if (!disposed) setCatalogError(message(error));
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
        setReadError(message(error));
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
      toast("运行中可追加文字，附件和论文选区可在下一轮发送");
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
      toast(message(error));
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
      toast(message(error));
    }
  }

  return (
    <div className="chat codex-panel">
      <div className="chat-head">
        {scopeSwitch}
        <select className="chat-title" value={session ?? ""} aria-label="Codex 会话" disabled={working} onChange={(event) => choose(event.target.value || null)}>
          <option value="">新会话</option>
          {recent.map((entry) => <option key={entry.id} value={entry.id}>{entry.title}</option>)}
        </select>
        <button className="ghost iconbtn" aria-label="新建 Codex 会话" title="新建 Codex 会话" disabled={working || !session} onClick={() => choose(null)}>
          <MessageSquarePlus size={15} aria-hidden />
        </button>
        {switchMode}
      </div>
      <div className="chat-scroll">
        <div className="chat-stream">
          {!loading && !view.items.length && !view.running && !readError && (
            <div className="chat-empty"><h3>交给 Codex 的研究任务</h3><p>可以读取附件、检索文库，并在当前会话继续追问。</p></div>
          )}
          {loading && <div className="tag" role="status">正在读取 Codex 会话…</div>}
          {view.items.map((item) => <EventItem key={item.id} item={item} />)}
          {view.running && <div className="tag" role="status">{view.status === "starting" ? "正在启动 Codex…" : "Codex 正在处理"}</div>}
          {view.status === "interrupted" && <div className="tag" role="status">已停止</div>}
          {view.approvals.map((approval) => (
            <div className="chat-system codex-approval" key={approval.id}>
              <strong>{approval.allow ? "Codex 请求修改工作区文件" : "Codex 请求额外权限"}</strong>
              {approval.detail && <pre>{approval.detail}</pre>}
              <div>
                {approval.allow && <button className="chat-retry-btn" onClick={() => void control((id) => api.decideCodexApproval(id, approval.id, true))}>允许本次</button>}
                <button className="chat-retry-btn" onClick={() => void control((id) => api.decideCodexApproval(id, approval.id, false))}>拒绝</button>
              </div>
            </div>
          ))}
          {(readError || view.notice) && <div className="chat-system" role="alert">{readError ?? view.notice}</div>}
          {catalogError && <div className="chat-system" role="alert">{catalogError}<button className="chat-retry-btn" onClick={() => setReloadCatalog((value) => value + 1)}>重试连接</button></div>}
          <div ref={end} />
        </div>
      </div>
      <Composer draft={draft} onDraft={(value) => { currentDraft.current = value; setDraft(value); }} onSend={() => void submit()}
        sending={working} sendDisabled={!model || loading || Boolean(readError) || (view.running && !view.can_control)}
        quote={quote} onClearQuote={onClearQuote} attachments={attachments} onAttachments={setAttachments}
        inputRef={input} readAttachment={(file) => readCodexAttachment(file, model?.images ?? false)} acceptFiles={codexAccept(model?.images ?? false)}
        onStop={view.can_control ? () => void control(api.stopCodexTurn) : undefined}
        placeholder={view.running ? "追加指令…" : "描述要交给 Codex 的任务"}
        note={scope.scope === "paper" ? "本轮提供当前论文和选区，可按需检索文库" : "Codex 可按需检索文库"}
        controls={<ModelPicker view={codexPickerView(models, model, effort)} label="Codex 模型" disabled={!model || view.running || working}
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

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "暂时无法连接 Codex，请稍后重试";
}
