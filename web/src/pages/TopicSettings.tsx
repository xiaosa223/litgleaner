// 课题设置：跟踪状态（启用、暂停）、研究描述、按新描述重新筛选已有论文（第 7.1、7.3、12.8 节）。
// 与命令行 topic activate / pause / backfill 等价，都不调用模型；重新筛选在确认后才排队。说明见 docs/TOPIC-DRAFT.md。
import { useEffect, useRef, useState } from "react";
import { missingModel, topicApi } from "../api";
import { useI18n, type UILanguage } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import type { TopicSummary } from "../topicView";
import { addSeedDoi, backfillText, formFrom, isDirty, LIMITS, profileBody, settingsError, type BackfillPlan, type ProfileForm, type TopicDetail } from "../topicSettings";
import { useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

const message = (cause: unknown, fallback: string, ui: UILanguage) => (cause instanceof Error ? settingsError(cause.message, ui) : fallback);

/** 一行常驻说明：成功后的下一步写在这里，不放在一闪而过的提示里 */
function Note({ text, bad = false }: { text: string | null; bad?: boolean }) {
  return <div className={`hint-line${bad ? " bad" : ""}`} role={bad ? "alert" : "status"}>{text}</div>;
}

function Tracking({ topic, onChanged, goQuery }: { topic: TopicSummary; onChanged: () => void; goQuery: () => void }) {
  const { ui, msg } = useI18n();
  const s = msg.topicSettings;
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const change = async (to: "activate" | "pause") => {
    setBusy(true); setNote(null);
    try {
      await (to === "activate" ? topicApi.activate(topic.id) : topicApi.pause(topic.id));
      toast(to === "activate" ? s.resumedToast : s.pausedToast);
      setNote({ bad: false, text: to === "activate" ? s.resumedNote : s.pausedNote });
      onChanged();
    } catch (cause) { setNote({ bad: true, text: message(cause, msg.common.actionFailed, ui) }); }
    finally { setBusy(false); }
  };
  const text = topic.status === "active" ? s.statusActiveText
    : topic.status === "paused" ? s.statusPausedText
      : topic.terms === 0 ? s.statusNewNoTermsText : s.statusNewReadyText;
  return (
    <section className="query-block">
      <h2 className="block-title">{s.trackingTitle}</h2>
      <div className="pcard"><div className="pcard-top">
        <div className="pcard-by" style={{ flex: 1 }}>{text}</div>
        {topic.status === "active" && <button className="ghost sm" disabled={busy} onClick={() => void change("pause")}>{s.pauseBtn}</button>}
        {topic.status !== "active" && topic.terms > 0 && <button className="primary sm" disabled={busy} onClick={() => void change("activate")}>{topic.status === "paused" ? s.resumeBtn : s.enableBtn}</button>}
        {topic.terms === 0 && <button className="primary sm" onClick={goQuery}>{s.goDraftBtn}</button>}
      </div></div>
      <Note text={note?.text ?? null} bad={note?.bad} />
    </section>
  );
}

function Profile({ detail, onSaved }: { detail: TopicDetail; onSaved: (saved: TopicDetail, changed: boolean) => void }) {
  const { ui, msg, t } = useI18n();
  const s = msg.topicSettings;
  const toast = useToast();
  const [form, setForm] = useState<ProfileForm>(() => ({
    ...formFrom(detail),
    seed_dois: detail.seed_dois ?? [],
    seed_collection: detail.seed_collection ?? "",
  }));
  const [seedInput, setSeedInput] = useState("");
  const [seedError, setSeedError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorLine = useRef<HTMLDivElement>(null);
  const normalizedDetail: TopicDetail = {
    ...detail,
    seed_dois: detail.seed_dois ?? [],
    seed_collection: detail.seed_collection ?? null,
  };
  const dirty = isDirty(form, normalizedDetail);
  useEffect(() => { if (error) errorLine.current?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [error]);
  const set = (key: "name" | "background" | "content") => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const setGoal = (i: number, text: string) => setForm({ ...form, goals: form.goals.map((g, j) => (j === i ? { ...g, text } : g)) });
  const addSeed = () => {
    const res = addSeedDoi(form.seed_dois ?? [], seedInput, ui);
    setSeedError(res.error);
    if (res.error) return;
    setForm({ ...form, seed_dois: res.dois });
    setSeedInput("");
  };
  const inFlight = useRef(false); // 按钮变灰前的连点也只发一次，否则新目标会被编两次号
  const save = async () => {
    const { body, error: invalid } = profileBody(form, ui);
    if (!body) { setError(invalid); return; }
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true); setError(null);
    try {
      const saved = await topicApi.saveProfile(detail.id, body);
      toast(msg.panel.notesTab.savedToast);
      onSaved(saved.topic, saved.changed); // 父组件换上带编号的新定义，这个表随之重建
    } catch (cause) { setError(message(cause, msg.common.saveRetry, ui)); setBusy(false); inFlight.current = false; }
  };
  return (
    <section className="query-block">
      <h2 className="block-title">{s.profileTitle}</h2>
      <p className="tag">{s.profileDesc}</p>
      <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <div className="form-row"><label htmlFor="s-name">{s.fieldName}</label>
          <input id="s-name" className="field" maxLength={LIMITS.name} value={form.name} onChange={set("name")} /></div>
        <div className="form-row"><label htmlFor="s-bg">{s.fieldBackground}</label>
          <textarea id="s-bg" className="field" maxLength={LIMITS.text} value={form.background} onChange={set("background")} /></div>
        <div className="form-row"><label htmlFor="s-ct">{s.fieldContent}</label>
          <textarea id="s-ct" className="field" maxLength={LIMITS.text} value={form.content} onChange={set("content")} /></div>
        <div role="group" aria-labelledby="s-goals">
          <div className="block-label" id="s-goals">{s.goalsTitle}</div>
          {form.goals.map((goal, i) => (
            <div className="query-row" key={goal.id ?? `new-${i}`}>
              <div className="query-fields two">
                <input className="field" aria-label={t(s.goalAria, { n: i + 1 })} maxLength={LIMITS.goal} value={goal.text} onChange={(e) => setGoal(i, e.target.value)} placeholder={s.goalPlaceholder} />
                <button className="ghost sm" aria-label={t(s.deleteGoalAria, { n: i + 1 })} onClick={() => setForm({ ...form, goals: form.goals.filter((_, j) => j !== i) })}>{msg.common.delete}</button>
              </div>
            </div>
          ))}
          {form.goals.length < LIMITS.goals && <button className="ghost sm" onClick={() => setForm({ ...form, goals: [...form.goals, { id: null, text: "" }] })}>{s.addGoalBtn}</button>}
        </div>
        <div role="group" aria-labelledby="s-seeds" style={{ marginTop: 14 }}>
          <div className="block-label" id="s-seeds">{s.seedsTitle}</div>
          {(form.seed_dois ?? []).map((doi) => (
            <div className="query-row" key={doi}>
              <div className="query-fields two">
                <span className="anchor-paper">{doi}</span>
                <button type="button" className="ghost sm" aria-label={t(s.deleteSeedAria, { doi })}
                  onClick={() => setForm({ ...form, seed_dois: (form.seed_dois ?? []).filter((d) => d !== doi) })}>{msg.common.delete}</button>
              </div>
            </div>
          ))}
          <div className="query-fields two" style={{ marginTop: 6 }}>
            <input className="field" aria-label={s.addSeedAria} value={seedInput}
              onChange={(e) => { setSeedInput(e.target.value); setSeedError(null); }}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addSeed(); } }}
              placeholder={s.seedPlaceholder} />
            <button type="button" className="ghost sm" disabled={!seedInput.trim()} onClick={addSeed}>{s.addSeedBtn}</button>
          </div>
          <Note text={seedError} bad />
          <div className="form-row" style={{ marginTop: 8 }}>
            <label htmlFor="s-seed-col">{s.seedCollectionLabel}</label>
            <input id="s-seed-col" className="field" maxLength={200} value={form.seed_collection ?? ""}
              onChange={(e) => setForm({ ...form, seed_collection: e.target.value })}
              placeholder={s.seedCollectionPlaceholder} />
          </div>
        </div>
      </fieldset>
      <div ref={errorLine}><Note text={error} bad /></div>
      <div className="dialog-actions" style={{ justifyContent: "flex-start" }}>
        <button className="primary" disabled={busy || !dirty} onClick={() => void save()}>{busy ? <Wait inButton>{msg.common.saving}</Wait> : s.saveProfileBtn}</button>
        {dirty && <button className="ghost" disabled={busy} onClick={() => { setForm(formFrom(detail)); setError(null); }}>{s.discardChangesBtn}</button>}
      </div>
    </section>
  );
}

function Backfill({ topicId, changed }: { topicId: string; changed: boolean }) {
  const { ui, msg, t } = useI18n();
  const s = msg.topicSettings;
  const requireModel = useModelSetup();
  const [plan, setPlan] = useState<BackfillPlan | null>(null);
  const [busy, setBusy] = useState<"preview" | "start" | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const preview = async () => {
    setBusy("preview"); setNote(null);
    try { setPlan(await topicApi.previewBackfill(topicId)); }
    catch (cause) { setNote({ bad: true, text: message(cause, s.queryError, ui) }); }
    finally { setBusy(null); }
  };
  const start = async (chosen: BackfillPlan) => {
    setBusy("start"); setNote(null);
    try {
      const { queued } = await topicApi.startBackfill(topicId, chosen.plan);
      setPlan(null);
      setNote({ bad: false, text: queued === 0 ? s.backfillNoneQueued : t(s.backfillQueuedNote, { n: queued }) });
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "triage", () => void start(chosen));
      else { setPlan(null); setNote({ bad: true, text: message(cause, msg.survey.surveyTab.submitFailed, ui) }); }
    } finally { setBusy(null); }
  };
  return (
    <section className="query-block">
      <h2 className="block-title">{s.backfillTitle}</h2>
      <p className="tag">{t(s.backfillDesc, { changedPrefix: changed ? s.backfillChangedPrefix : "" })}</p>
      {plan && <div className="pcard" role="status">{backfillText(plan, ui)}</div>}
      <Note text={note?.text ?? null} bad={note?.bad} />
      <div className="dialog-actions" style={{ justifyContent: "flex-start" }}>
        {plan && plan.papers > 0
          ? <><button className="primary" disabled={busy !== null} onClick={() => void start(plan)}>{busy === "start" ? <Wait inButton>{msg.survey.papers.submittingBtn}</Wait> : t(s.backfillConfirmBtn, { n: plan.papers })}</button>
            <button className="ghost" disabled={busy !== null} onClick={() => setPlan(null)}>{msg.common.cancel}</button></>
          : <button className="ghost" disabled={busy !== null} onClick={() => void preview()}>{busy === "preview" ? <Wait inButton>{s.backfillCountingBtn}</Wait> : s.backfillPreviewBtn}</button>}
      </div>
    </section>
  );
}

export function SettingsTab({ topic, onChanged, goQuery }: { topic: TopicSummary; onChanged: () => void; goQuery: () => void }) {
  const { msg } = useI18n();
  const s = msg.topicSettings;
  const [loaded, retry] = useAsync(() => topicApi.detail(topic.id), [topic.id]);
  // 保存后直接用服务端返回的定义，不再请求一次；version 让编辑表和回填预览随之重建
  const [saved, setSaved] = useState<{ detail: TopicDetail; version: number; changed: boolean } | null>(null);
  if (loaded.state === "loading" && !saved) return <div className="view-msg"><Wait>{s.loadingTopic}</Wait></div>;
  if (loaded.state === "error" && !saved) {
    return <div className="view-msg">{loaded.message} <button className="ghost sm" onClick={retry}>{msg.common.retry}</button></div>;
  }
  const detail = saved?.detail ?? (loaded.state === "ready" ? loaded.data : null);
  if (!detail) return null;
  const version = saved?.version ?? 0;
  return (
    <>
      <Tracking topic={topic} onChanged={onChanged} goQuery={goQuery} />
      <Profile key={`profile-${version}`} detail={detail} onSaved={(next, changed) => {
        setSaved((prev) => ({ detail: next, version: (prev?.version ?? 0) + 1, changed: (prev?.changed ?? false) || changed }));
        onChanged();
      }} />
      {saved?.changed && saved.detail.status === "active" && <p className="tag" role="status">{s.afterSaveActiveHint}</p>}
      {topic.status === "active" && <Backfill key={`backfill-${version}`} topicId={topic.id} changed={saved?.changed ?? false} />}
    </>
  );
}
