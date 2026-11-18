// 课题：列表、新建，以及每个课题一页（调研进度、阅读路线、课题地图、检索词、论文、课题设置）。第 7.5、12.8 节。
import { ChevronLeft, Compass } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, missingModel, topicApi } from "../api";
import { useModelSetup } from "../ModelSetup";
import { mergeLibrary } from "../library";
import { PaperCard } from "../PaperCard";
import { navigate, paths } from "../router";
import { DOCUMENT_ACCEPT, documentError, documentProblem, markAutoDraft, profileForm } from "../topicProfile";
import { topicStatus, type TopicSummary } from "../topicView";
import type { Inbox } from "../types";
import { Modal } from "../ui";
import { useAsync, type Async } from "../useAsync";
import { useIndicator, usePaneSlide } from "../useMotion";
import { QueryTab } from "./TopicQuery";
import { ExportTab } from "./TopicExport";
import { RubricTab } from "./TopicRubric";
import { SettingsTab } from "./TopicSettings";
import { MapTab, RouteTab } from "./TopicRoute";
import { SurveyTab } from "./TopicSurvey";
import { Wait } from "../Wait";

function createError(error: unknown): string {
  if (error instanceof ApiError && error.message === "topic_save_failed") return "课题没有保存成功：数据目录可能不可写，检查后再试。";
  if (error instanceof ApiError && error.message === "topic_exists") return "刚好有同名的课题文件，再点一次创建即可。";
  return error instanceof Error ? error.message : "创建失败";
}

/** 拖入或选择任务书、开题报告、比赛文档，推断画像后预填表单（ADR 0012）。 */
function DocumentDrop({ onGuess }: { onGuess: (form: ReturnType<typeof profileForm>, name: string) => void }) {
  const requireModel = useModelSetup();
  const [state, setState] = useState<{ busy: boolean; text: string | null; bad: boolean }>({ busy: false, text: null, bad: false });
  const [over, setOver] = useState(false);
  const read = async (file: File) => {
    const problem = documentProblem(file);
    if (problem) { setState({ busy: false, text: problem, bad: true }); return; }
    setState({ busy: true, text: `正在读取“${file.name}”并整理研究画像，通常十几秒到一分钟…`, bad: false });
    try {
      const guess = await topicApi.profileFromDocument(file);
      onGuess(profileForm(guess), file.name);
      setState({ busy: false, text: `已根据“${file.name}”填好下面的内容，看一眼没问题就可以创建。`, bad: false });
    } catch (error) {
      const task = missingModel(error);
      if (task !== null) { setState({ busy: false, text: null, bad: false }); requireModel(task || "profile", () => void read(file)); return; }
      const code = error instanceof ApiError ? error.message : "";
      setState({ busy: false, text: documentError(code), bad: true });
    }
  };
  const pick = (files: FileList | null) => { if (files?.[0] && !state.busy) void read(files[0]); };
  return (
    <div className="form-row">
      <label htmlFor="t-doc" className={`drop${over ? " over" : ""}`} style={{ display: "block", border: "1px dashed var(--line, #ccc)", borderRadius: 8, padding: "14px 12px", textAlign: "center", cursor: state.busy ? "progress" : "pointer" }}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }}>
        <b>{state.busy ? <Wait>正在读取…</Wait> : "把任务书、开题报告或比赛文档拖到这里"}</b>
        <div className="tag">也可以点这里选择文件。支持 PDF、Word（.docx）、Markdown、纯文本，不超过 20 MB；会调用一次模型。</div>
      </label>
      <input id="t-doc" type="file" accept={DOCUMENT_ACCEPT} hidden disabled={state.busy} onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
      {state.text && <div className={`hint-line${state.bad ? " bad" : " ok"}`} role={state.bad ? "alert" : "status"}>{state.text}</div>}
    </div>
  );
}

function NewTopic({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState({ name: "", background: "", content: "", goals: "" });
  const [fromDocument, setFromDocument] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const goals = form.goals.split("\n").map((g) => g.trim()).filter(Boolean);
  const ready = [form.name, form.background, form.content].every((v) => v.trim() !== "") && goals.length > 0;
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const submit = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const created = await topicApi.create({ name: form.name.trim(), background: form.background.trim(), content: form.content.trim(), goals });
      if (fromDocument) markAutoDraft(created.id); // 进入课题页后自动起草检索词
      onClose();
      navigate(paths.topic(created.id));
    } catch (error) {
      setMessage(createError(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal onClose={onClose} title="新建课题" width={560}>
      <p className="tag" style={{ margin: "-6px 0 12px", fontSize: 12 }}>用你自己的话写就行，或者直接放入现成的文档自动填写。系统会据此起草检索式，并逐个解释为什么选这些词。</p>
      <DocumentDrop onGuess={(guess) => { setForm(guess); setFromDocument(true); setMessage(null); }} />
      <div className="form-row"><label htmlFor="t-name">课题名称</label>
        <input id="t-name" className="field" autoFocus value={form.name} onChange={set("name")} placeholder="例如：脑电基础模型" /></div>
      <div className="form-row"><label htmlFor="t-bg">研究背景</label>
        <textarea id="t-bg" className="field" value={form.background} onChange={set("background")} placeholder="这个领域现在是什么情况，要解决的问题为什么重要" /></div>
      <div className="form-row"><label htmlFor="t-ct">研究内容</label>
        <textarea id="t-ct" className="field" value={form.content} onChange={set("content")} placeholder="打算研究什么、用什么方法；关心什么、不关心什么" /></div>
      <div className="form-row"><label htmlFor="t-goals">研究目标（一行一个）</label>
        <textarea id="t-goals" className="field" value={form.goals} onChange={set("goals")} placeholder={"例如：找到适合小样本的预训练方法\n比较不同通道排布下的迁移效果"} /></div>
      <div className={`hint-line${message ? " bad" : ""}`} role="status">{message}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>取消</button>
        <button className="primary" disabled={!ready || busy} onClick={() => void submit()}>{busy ? <Wait inButton>正在创建…</Wait> : fromDocument ? "创建并起草检索词" : "创建课题"}</button>
      </div>
    </Modal>
  );
}

function Goals({ topic }: { topic: Pick<TopicSummary, "goals"> }) {
  return (
    <ul className="goals">
      {topic.goals.map((goal) => <li key={goal.id}><span className="goal">{goal.id}</span> {goal.text}</li>)}
    </ul>
  );
}

export function Topics({ inbox }: { inbox: Async<Inbox> }) {
  const [list] = useAsync(() => topicApi.list(), []);
  const [creating, setCreating] = useState(window.location.hash === "#new");
  useEffect(() => {
    const onHash = () => window.location.hash === "#new" && setCreating(true);
    window.addEventListener("popstate", onHash);
    return () => window.removeEventListener("popstate", onHash);
  }, []);
  const head = (
    <div className="screen-head">
      <h1>课题</h1><span className="sub">调研一个方向，并持续跟踪新论文</span>
      <button className="primary sm end" onClick={() => setCreating(true)}>新建课题</button>
    </div>
  );
  const close = () => {
    setCreating(false);
    if (window.location.hash) window.history.replaceState(window.history.state, "", paths.topics);
  };
  const dialog = creating && <NewTopic onClose={close} />;
  if (list.state === "loading") return <div className="screen-in">{head}<div className="view-msg"><Wait>正在加载…</Wait></div>{dialog}</div>;
  if (list.state === "error") return <div className="screen-in">{head}<div className="view-msg">{list.message}</div>{dialog}</div>;
  const papers = inbox.state === "ready" ? mergeLibrary(inbox.data) : [];
  return (
    <div className="screen-in">
      {head}
      {list.data.length === 0 && (
        <div className="empty">
          <span className="ico"><Compass size={20} aria-hidden /></span>
          <h2>还没有课题</h2>
          <p>写下研究背景、内容和目标，系统会找这个方向已有的论文，告诉你先读哪几篇，之后每天跟踪新论文。</p>
          <button className="primary" onClick={() => setCreating(true)}>新建课题</button>
        </div>
      )}
      {list.data.map((topic) => {
        const { label, hint } = topicStatus(topic);
        return (
        <button key={topic.id} className="pcard topic-card" onClick={() => navigate(paths.topic(topic.id))}>
          <div className="pcard-top">
            <h3>{topic.name}</h3>
            {label && <span className="badge b-state">{label}</span>}
            <span className="pcard-by" style={{ marginLeft: "auto" }}>{hint ?? `${papers.filter((p) => p.topic_id === topic.id).length} 篇推荐`}</span>
          </div>
          <Goals topic={topic} />
        </button>
        );
      })}
      {dialog}
    </div>
  );
}

type Tab = "query" | "survey" | "route" | "map" | "export" | "rubric" | "papers" | "settings";
const TAB_ORDER: Tab[] = ["survey", "route", "map", "export", "query", "rubric", "papers", "settings"];

/** 从别的页面直接打开某个标签：/topics/<id>#route（首页“课题调研”用）。读完就从地址里去掉。 */
function tabFromHash(): Tab | null {
  const hash = window.location.hash.slice(1);
  if (!(TAB_ORDER as string[]).includes(hash)) return null;
  window.history.replaceState(window.history.state, "", window.location.pathname);
  return hash as Tab;
}

export function TopicPage({ topicId, inbox, reload }: { topicId: string; inbox: Async<Inbox>; reload: () => void }) {
  const [chosen, setTab] = useState<Tab | null>(tabFromHash);
  const [list, reloadList] = useAsync(() => topicApi.list(), [topicId]);
  const tabsRef = useIndicator<HTMLDivElement>();
  const panesRef = usePaneSlide<HTMLDivElement>(TAB_ORDER, chosen);
  const loaded = list.state === "ready" ? list.data.find((t) => t.id === topicId) : undefined;
  // 第一次读到课题时定下默认标签：新课题先起草检索词（调研要用它），之后不随数据刷新跳动
  useEffect(() => { if (chosen === null && loaded) setTab(loaded.terms === 0 ? "query" : "survey"); }, [chosen, loaded]);
  const crumb = <div className="crumb"><a href={paths.topics} onClick={(e) => { e.preventDefault(); navigate(paths.topics); }}><ChevronLeft size={14} aria-hidden />课题</a></div>;
  if (list.state === "loading") return <div className="screen-in">{crumb}<div className="view-msg"><Wait>正在加载…</Wait></div></div>;
  if (list.state === "error") return <div className="screen-in">{crumb}<div className="view-msg">{list.message}</div></div>;
  const topic = list.data.find((t) => t.id === topicId);
  if (!topic) {
    return <div className="screen-in">{crumb}<div className="empty"><h2>没有找到这个课题</h2><p>课题文件可能被删除或改名了。</p></div></div>;
  }
  const papers = (inbox.state === "ready" ? mergeLibrary(inbox.data) : []).filter((p) => p.topic_id === topic.id);
  const labels: Record<Tab, string> = { survey: "调研进度", route: "阅读路线", map: "课题地图", export: "对比与综述", query: "检索词", rubric: "评分准则", papers: `每日推荐 ${papers.length}`, settings: "课题设置" };
  const tabs = TAB_ORDER.map((key): [Tab, string] => [key, labels[key]]);
  const tab = chosen ?? (topic.terms === 0 ? "query" : "survey");
  const { label } = topicStatus(topic);
  return (
    <div className="screen-in">
      {crumb}
      <div className="screen-head" style={{ marginBottom: 4 }}><h1>{topic.name}</h1>{label && <span className="badge b-state">{label}</span>}</div>
      <Goals topic={topic} />
      <div className="subtabs" role="tablist" ref={tabsRef}>
        {tabs.map(([key, text]) => <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{text}</button>)}
      </div>
      <div ref={panesRef}>
      {tab === "survey" && <SurveyTab topicId={topic.id} onRoute={() => setTab("route")} />}
      {tab === "route" && <RouteTab topicId={topic.id} />}
      {tab === "map" && <MapTab topicId={topic.id} />}
      {tab === "export" && <ExportTab topicId={topic.id} />}
      {/* 一直挂着，切到别的标签再回来时没保存的修改还在 */}
      <div hidden={tab !== "query"}>
        <QueryTab key={topic.id} topicId={topic.id} active={topic.status === "active"} onSaved={(status) => {
          if (topic.status !== "active" && status === "active") setTab("survey"); // 刚启用：下一步是调研
          reloadList(); reload();
        }} />
      </div>
      <div hidden={tab !== "rubric"}>
        <RubricTab key={topic.id} topicId={topic.id} onChanged={() => { reloadList(); reload(); }} />
      </div>
      <div hidden={tab !== "settings"}>
        <SettingsTab key={topic.id} topic={topic} goQuery={() => setTab("query")} onChanged={() => { reloadList(); reload(); }} />
      </div>
      {tab === "papers" && (papers.length === 0
        ? <div className="empty"><p>每天检索到的这个课题的新论文，筛选评分后会推荐到这里。调研找到的论文在“阅读路线”和“课题地图”里。</p></div>
        : papers.map((item) => <PaperCard key={item.paper_id} item={item} onChange={reload} showTopic={false} />))}
      </div>
    </div>
  );
}
