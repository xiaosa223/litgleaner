// 课题：列表、新建，以及每个课题一页（调研进度、阅读路线、课题地图、检索词、论文、课题设置）。第 7.5、12.8 节。
import { ChevronLeft, Compass } from "lucide-react";
import { useEffect, useState } from "react";
import { GoalProfiles } from "../GoalLabel";
import { ApiError, missingModel, topicApi } from "../api";
import { useModelSetup } from "../ModelSetup";
import { Recommendations } from "../Recommendations";
import { navigate, paths, useLocationHash } from "../router";
import { DOCUMENT_ACCEPT, documentError, documentProblem, markAutoDraft, profileForm } from "../topicProfile";
import { topicStatus, type TopicSummary } from "../topicView";
import type { Inbox } from "../types";
import { Modal } from "../ui";
import { useI18n } from "../i18n";
import { useAsync, type Async } from "../useAsync";
import { useIndicator, usePaneSlide } from "../useMotion";
import { QueryTab } from "./TopicQuery";
import { ExportTab } from "./TopicExport";
import { RubricTab } from "./TopicRubric";
import { SettingsTab } from "./TopicSettings";
import { MapTab, RouteTab } from "./TopicRoute";
import { SurveyTab } from "./TopicSurvey";
import { TopicAuditTab } from "./TopicAudit";
import { Wait } from "../Wait";
import { CanvasList } from "../canvas/CanvasList";

function createError(error: unknown, topicsMsg: ReturnType<typeof useI18n>["msg"]["topics"]): string {
  if (error instanceof ApiError && error.message === "topic_save_failed") return topicsMsg.createErrorSaveFailed;
  if (error instanceof ApiError && error.message === "topic_exists") return topicsMsg.createErrorExists;
  return error instanceof Error ? error.message : topicsMsg.createErrorFallback;
}

/** 拖入或选择任务书、开题报告、比赛文档，推断画像后预填表单（ADR 0012）。 */
function DocumentDrop({ onGuess }: { onGuess: (form: ReturnType<typeof profileForm>, name: string) => void }) {
  const { ui, msg, t } = useI18n();
  const requireModel = useModelSetup();
  const [state, setState] = useState<{ busy: boolean; text: string | null; bad: boolean }>({ busy: false, text: null, bad: false });
  const [over, setOver] = useState(false);
  const read = async (file: File) => {
    const problem = documentProblem(file, ui);
    if (problem) { setState({ busy: false, text: problem, bad: true }); return; }
    setState({ busy: true, text: t(msg.topics.docReadingProgress, { name: file.name }), bad: false });
    try {
      const guess = await topicApi.profileFromDocument(file);
      onGuess(profileForm(guess), file.name);
      setState({ busy: false, text: t(msg.topics.docFilledToast, { name: file.name }), bad: false });
    } catch (error) {
      const task = missingModel(error);
      if (task !== null) { setState({ busy: false, text: null, bad: false }); requireModel(task || "profile", () => void read(file)); return; }
      const code = error instanceof ApiError ? error.message : "";
      setState({ busy: false, text: documentError(code, ui), bad: true });
    }
  };
  const pick = (files: FileList | null) => { if (files?.[0] && !state.busy) void read(files[0]); };
  return (
    <div className="form-row">
      <label htmlFor="t-doc" className={`drop${over ? " over" : ""}`} style={{ display: "block", border: "1px dashed var(--line, #ccc)", borderRadius: 8, padding: "14px 12px", textAlign: "center", cursor: state.busy ? "progress" : "pointer" }}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }}>
        <b>{state.busy ? <Wait>{msg.topics.docReadingBtn}</Wait> : msg.topics.createDrop}</b>
        <div className="tag">{msg.topics.createDropHint}</div>
      </label>
      <input id="t-doc" type="file" accept={DOCUMENT_ACCEPT} hidden disabled={state.busy} onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
      {state.text && <div className={`hint-line${state.bad ? " bad" : " ok"}`} role={state.bad ? "alert" : "status"}>{state.text}</div>}
    </div>
  );
}

function NewTopic({ onClose }: { onClose: () => void }) {
  const { msg } = useI18n();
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
      setMessage(createError(error, msg.topics));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal onClose={onClose} title={msg.topics.createTitle} width={560}>
      <p className="tag" style={{ margin: "-6px 0 12px", fontSize: 12 }}>{msg.topics.createLead}</p>
      <DocumentDrop onGuess={(guess) => { setForm(guess); setFromDocument(true); setMessage(null); }} />
      <div className="form-row"><label htmlFor="t-name">{msg.topics.nameLabel}</label>
        <input id="t-name" className="field" autoFocus value={form.name} onChange={set("name")} placeholder={msg.topics.namePlaceholder} /></div>
      <div className="form-row"><label htmlFor="t-bg">{msg.topics.bgLabel}</label>
        <textarea id="t-bg" className="field" value={form.background} onChange={set("background")} /></div>
      <div className="form-row"><label htmlFor="t-ct">{msg.topics.ctLabel}</label>
        <textarea id="t-ct" className="field" value={form.content} onChange={set("content")} /></div>
      <div className="form-row"><label htmlFor="t-goals">{msg.topics.goalsLabel}</label>
        <textarea id="t-goals" className="field" value={form.goals} onChange={set("goals")} /></div>
      <div className={`hint-line${message ? " bad" : ""}`} role="status">{message}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary" disabled={!ready || busy} onClick={() => void submit()}>{busy ? <Wait inButton>{msg.topics.creatingBtn}</Wait> : fromDocument ? msg.topics.createDraftBtn : msg.topics.createBtn}</button>
      </div>
    </Modal>
  );
}

function Goals({ topic }: { topic: Pick<TopicSummary, "goals"> }) {
  return (
    <ol className="goals">
      {topic.goals.map((goal) => <li key={goal.id}>{goal.text}</li>)}
    </ol>
  );
}

export function Topics({ inbox }: { inbox: Async<Inbox> }) {
  const { ui, msg, t } = useI18n();
  const [list] = useAsync(() => topicApi.list(), []);
  const [creating, setCreating] = useState(window.location.hash === "#new");
  useEffect(() => {
    const onHash = () => window.location.hash === "#new" && setCreating(true);
    window.addEventListener("popstate", onHash);
    return () => window.removeEventListener("popstate", onHash);
  }, []);
  const head = (
    <div className="screen-head">
      <h1>{msg.topics.title}</h1><span className="sub">{msg.topics.subtitle}</span>
      <button className="primary sm end" onClick={() => setCreating(true)}>{msg.topics.newTopic}</button>
    </div>
  );
  const close = () => {
    setCreating(false);
    if (window.location.hash) window.history.replaceState(window.history.state, "", paths.topics);
  };
  const dialog = creating && <NewTopic onClose={close} />;
  if (list.state === "loading") return <div className="screen-in">{head}<div className="view-msg"><Wait>{msg.common.loading}</Wait></div>{dialog}</div>;
  if (list.state === "error") return <div className="screen-in">{head}<div className="view-msg">{list.message}</div>{dialog}</div>;
  const counts = inbox.state === "ready" ? inbox.data.recommendation_counts : {};
  return (
    <div className="screen-in">
      {head}
      {list.data.length === 0 && (
        <div className="empty">
          <span className="ico"><Compass size={20} aria-hidden /></span>
          <h2>{msg.topics.emptyTitle}</h2>
          <p>{msg.topics.emptyBody}</p>
          <button className="primary" onClick={() => setCreating(true)}>{msg.topics.newTopic}</button>
        </div>
      )}
      {list.data.map((topic) => {
        const { label, hint } = topicStatus(topic, ui);
        return (
        <button key={topic.id} className="pcard topic-card" onClick={() => navigate(paths.topic(topic.id))}>
          <div className="pcard-top">
            <h3>{topic.name}</h3>
            {label && <span className="badge b-state">{label}</span>}
            <span className="pcard-by" style={{ marginLeft: "auto" }}>{hint ?? t(msg.topics.recommendedCount, { n: counts[topic.id] ?? 0 })}</span>
          </div>
          <Goals topic={topic} />
        </button>
        );
      })}
      {dialog}
    </div>
  );
}

type Tab = "query" | "survey" | "route" | "map" | "desk" | "export" | "rubric" | "papers" | "audit" | "settings";
const TAB_ORDER: Tab[] = ["survey", "route", "map", "desk", "export", "query", "rubric", "papers", "audit", "settings"];

export function TopicPage({ topicId, inbox, reload }: { topicId: string; inbox: Async<Inbox>; reload: () => void }) {
  const { ui, msg, t } = useI18n();
  const hash = useLocationHash();
  const chosen = TAB_ORDER.find(tab => tab === hash) ?? null;
  const setTab = (tab: Tab) => { if (tab !== chosen) navigate(paths.topic(topicId) + "#" + tab); };
  const [list, reloadList] = useAsync(() => topicApi.list(), [topicId]);
  const tabsRef = useIndicator<HTMLDivElement>();
  const panesRef = usePaneSlide<HTMLDivElement>(TAB_ORDER, chosen);
  const crumb = <div className="crumb"><a href={paths.topics} onClick={(e) => { e.preventDefault(); navigate(paths.topics); }}><ChevronLeft size={14} aria-hidden />{msg.topics.title}</a></div>;
  if (list.state === "loading") return <div className="screen-in">{crumb}<div className="view-msg"><Wait>{msg.common.loading}</Wait></div></div>;
  if (list.state === "error") return <div className="screen-in">{crumb}<div className="view-msg">{list.message}</div></div>;
  const topic = list.data.find((t) => t.id === topicId);
  if (!topic) {
    return <div className="screen-in">{crumb}<div className="empty"><h2>{msg.topics.notFoundTitle}</h2><p>{msg.topics.notFoundBody}</p></div></div>;
  }
  const count = inbox.state === "ready" ? inbox.data.recommendation_counts[topic.id] ?? 0 : 0;
  const labels: Record<Tab, string> = {
    survey: msg.topics.tabs.survey, route: msg.topics.tabs.route, map: msg.topics.tabs.map,
    desk: msg.topics.tabs.desk, export: msg.topics.tabs.export, query: msg.topics.tabs.query,
    rubric: msg.topics.tabs.rubric, papers: t(msg.topics.tabs.papers, { n: count }),
    audit: msg.topics.tabs.audit, settings: msg.topics.tabs.settings,
  };
  const tabs = TAB_ORDER.map((key): [Tab, string] => [key, labels[key]]);
  const tab = chosen ?? (topic.terms === 0 ? "query" : "survey");
  const { label } = topicStatus(topic, ui);
  return (
    <div className="screen-in">
      <GoalProfiles.Provider value={[topic]}>
      {crumb}
      <div className="screen-head" style={{ marginBottom: 4 }}><h1>{topic.name}</h1>{label && <span className="badge b-state">{label}</span>}</div>
      <Goals topic={topic} />
      <div className="subtabs" role="tablist" ref={tabsRef}>
        {tabs.map(([key, text]) => <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{text}</button>)}
      </div>
      <div ref={panesRef}>
      {tab === "survey" && <SurveyTab topicId={topic.id} goals={topic.goals} onRoute={() => setTab("route")} />}
      {tab === "route" && <RouteTab topicId={topic.id} />}
      {tab === "map" && <MapTab topicId={topic.id} />}
      {tab === "desk" && <CanvasList topicId={topic.id} goals={topic.goals} />}
      {tab === "export" && <ExportTab topicId={topic.id} />}
      {/* 一直挂着，切到别的标签再回来时没保存的修改还在 */}
      <div hidden={tab !== "query"}>
        <QueryTab key={topic.id} topicId={topic.id} active={topic.status === "active"} onSaved={(status) => {
          if (topic.status !== "active" && status === "active") setTab("survey"); // 刚启用：下一步是调研
          reloadList(); reload();
        }} />
      </div>
      <div data-rubric-tab hidden={tab !== "rubric"}>
        <RubricTab key={topic.id} topicId={topic.id} active={tab === "rubric"} onChanged={() => { reloadList(); reload(); }} />
      </div>
      <div hidden={tab !== "settings"}>
        <SettingsTab key={topic.id} topic={topic} goQuery={() => setTab("query")} onChanged={() => { reloadList(); reload(); }} />
      </div>
      {tab === "papers" && <Recommendations topicId={topic.id} total={count} reload={reload} />}
      {tab === "audit" && <TopicAuditTab topicId={topic.id} />}
      </div>
      </GoalProfiles.Provider>
    </div>
  );
}
