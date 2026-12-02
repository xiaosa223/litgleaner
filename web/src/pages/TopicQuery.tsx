// 检索词：模型起草（先预览费用再确认）→ 研究者逐条修改 → 保存并启用（第 7.2 节，docs/TOPIC-DRAFT.md）。
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, missingModel, topicApi } from "../api";
import { useI18n } from "../i18n";
import { useModelSetup } from "../ModelSetup";
import { savedTask, saveTask } from "../prefs";
import { takeAutoDraft } from "../topicProfile";
import { money, jobText } from "../topicView";
import { addAnchorPaper, anchorAdvice, draftEditor, editorFrom, queryBody, queryError, reasonFor, unresolvedWorks, type DraftPreview, type DraftStatus, type DraftView, type Editor, type QueryDraft, type SuggestedVenue } from "../topicQuery";
import { Modal, useToast } from "../ui";
import { CountButton, Hits, useTermCounts, type TermCountState } from "./TermCounts";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

const POLL_MS = 3000;

const LOST_AFTER = 3; // 连续几次查不到进度才提示，偶尔一次网络抖动不打扰

function useDraftJob(topicId: string, onDone: (draft: QueryDraft | null) => void) {
  const [job, setJob] = useState<DraftStatus | null>(null);
  const [pending, setPending] = useState(() => savedTask("draft-job", topicId));
  const [failures, setFailures] = useState(0);
  useEffect(() => {
    if (!pending) return;
    let alive = true;
    let timer = 0;
    const check = () => topicApi.draftJob(topicId, pending).then((status) => {
      if (!alive) return;
      setJob(status);
      setFailures(0);
      if (status.status === "pending") { timer = window.setTimeout(check, POLL_MS); return; }
      saveTask("draft-job", topicId, null);
      setPending(null);
      if (status.status === "done") onDone(status.draft);
    }, (error: unknown) => {
      if (!alive) return;
      if (error instanceof ApiError && error.status === 404) { saveTask("draft-job", topicId, null); setPending(null); return; }
      setFailures((n) => n + 1);
      timer = window.setTimeout(check, POLL_MS); // 上一次请求结束后再查，慢响应不会叠在一起
    });
    void check();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [topicId, pending, onDone]);
  const track = useCallback((status: DraftStatus) => {
    setJob(status);
    if (status.status === "pending") { saveTask("draft-job", topicId, status.job_key); setPending(status.job_key); }
    else if (status.status === "done") onDone(status.draft);
  }, [topicId, onDone]);
  return { job, drafting: pending !== null, lost: failures >= LOST_AFTER, track };
}

function ConfirmDraft({ plan, busy, error, onStart, onClose }: {
  plan: DraftPreview; busy: boolean; error: string | null; onStart: () => void; onClose: () => void;
}) {
  const { ui, msg, t } = useI18n();
  const q = msg.topicQuery;
  const cost = plan.cached ? q.draftCostCached
    : plan.estimated_usd === null ? q.draftCostUnknown
      : t(q.draftCostAmount, { amount: money(plan.estimated_usd, ui) });
  return (
    <Modal title={q.confirmDraftTitle} onClose={onClose} width={520}>
      <p className="d">
        {t(q.draftModalIntro, {
          seedsPart: plan.seed_titles.length > 0 ? t(q.draftModalSeedsPart, { n: plan.seed_titles.length }) : "",
          cost,
        })}
      </p>
      <p className="d">{q.draftModalNoAuto}</p>
      {plan.seeds_missing.length > 0 && <p className="d tag">{t(q.seedsMissing, { n: plan.seeds_missing.length, names: plan.seeds_missing.join(q.seedsJoiner) })}</p>}
      {(plan.suggested_venues?.length ?? 0) > 0 && (
        <p className="d tag">
          {t(q.suggestedVenuesLine, {
            items: plan.suggested_venues!.map((v) =>
              t(q.venueCountSuffix, { venue: v.venue, n: v.count, matched: v.matched_sets.length ? ` · ${v.matched_sets.join("/")}` : "" }),
            ).join(msg.topicExport.semicolonJoiner),
          })}
        </p>
      )}
      <div className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onClose}>{msg.common.cancel}</button>
        <button className="primary" disabled={busy} onClick={onStart}>{busy ? <Wait inButton>{msg.survey.papers.submittingBtn}</Wait> : q.startDraftBtn}</button>
      </div>
    </Modal>
  );
}

function Reason({ text }: { text: string | null }) {
  const { msg } = useI18n();
  return text ? <div className="why"><span className="badge b-model">{msg.topicQuery.modelReasonBadge}</span> {text}</div> : null;
}

function AnchorPapers({ editor, draft, onChange }: { editor: Editor; draft: QueryDraft | null; onChange: (e: Editor) => void }) {
  const { ui, msg, t } = useI18n();
  const q = msg.topicQuery;
  const [text, setText] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const add = () => {
    const added = addAnchorPaper(editor, text, ui);
    setProblem(added.error);
    if (added.error) return;
    onChange(added.editor);
    setText("");
  };
  return (
    <>
      <h2 className="block-title">{q.anchorsTitle}</h2>
      <p className="tag">{q.anchorsDesc}</p>
      {editor.anchorPapers.map((paper) => (
        <div className="query-row" key={paper.doi}>
          <div className="query-fields two">
            <div className="anchor-paper"><span>{paper.title ?? paper.doi}</span>{paper.title && <span className="tag">{paper.doi}</span>}</div>
            <button className="ghost sm" aria-label={t(q.removeAnchorAria, { doi: paper.doi })} onClick={() => onChange({ ...editor, anchorPapers: editor.anchorPapers.filter((p) => p.doi !== paper.doi) })}>{msg.common.delete}</button>
          </div>
        </div>
      ))}
      {unresolvedWorks(draft).map((work) => (
        <p key={work.title} className="tag">{t(q.unresolvedWork, { title: work.title })}</p>
      ))}
      <div className="query-fields two anchor-add">
        <input className="field" aria-label={q.anchorDoiAria} value={text} onChange={(e) => { setText(e.target.value); setProblem(null); }}
          onKeyDown={(e) => { if (e.key === "Enter") add(); }} placeholder={q.anchorDoiPlaceholder} />
        <button className="ghost sm" disabled={!text.trim()} onClick={add}>{q.addBtn}</button>
      </div>
      <div className={`hint-line${problem ? " bad" : ""}`} role="alert">{problem}</div>
    </>
  );
}

function TermRows({ editor, draft, counts, onChange }: { editor: Editor; draft: QueryDraft | null; counts: TermCountState; onChange: (e: Editor) => void }) {
  const { ui, msg, t } = useI18n();
  const q = msg.topicQuery;
  const setInclude = (i: number, field: "term" | "synonyms", value: string) =>
    onChange({ ...editor, include: editor.include.map((row, j) => (j === i ? { ...row, [field]: value } : row)) });
  const setAnchor = (i: number, anchor: boolean) =>
    onChange({ ...editor, include: editor.include.map((row, j) => (j === i ? { ...row, anchor } : row)) });
  const advice = anchorAdvice(editor, ui);
  return (
    <section className="query-block">
      <h2 className="block-title">{q.termsTitle}</h2>
      <p className="tag">{q.termsDesc}</p>
      {editor.include.map((row, i) => (
        <div className="query-row" key={i}>
          <div className="query-fields must">
            <input className="field" aria-label={t(q.termInputAria, { n: i + 1 })} value={row.term} onChange={(e) => setInclude(i, "term", e.target.value)} placeholder={q.termPlaceholder} />
            <input className="field" aria-label={t(q.synonymsInputAria, { n: i + 1 })} value={row.synonyms} onChange={(e) => setInclude(i, "synonyms", e.target.value)} placeholder={q.synonymsPlaceholder} />
            <label className="query-must"><input type="checkbox" checked={row.anchor} onChange={(e) => setAnchor(i, e.target.checked)} />{q.mustAppear}</label>
            <button className="ghost sm" aria-label={t(q.removeTermAria, { n: i + 1 })} onClick={() => onChange({ ...editor, include: editor.include.filter((_, j) => j !== i) })}>{msg.common.delete}</button>
          </div>
          <Reason text={reasonFor(draft, "include", row.term)} />
          <Hits item={counts.hitsFor(editor, row)} />
        </div>
      ))}
      <button className="ghost sm" onClick={() => onChange({ ...editor, include: [...editor.include, { term: "", synonyms: "", anchor: false }] })}>{q.addTermBtn}</button>
      <CountButton state={counts} editor={editor} />
      {advice && <p className="tag query-advice" role="note">{advice}</p>}
      <AnchorPapers editor={editor} draft={draft} onChange={onChange} />
      <h2 className="block-title">{q.excludeTitle}</h2>
      <p className="tag">{q.excludeDesc}</p>
      {editor.exclude.map((term, i) => (
        <div className="query-row" key={i}>
          <div className="query-fields two">
            <input className="field" aria-label={t(q.excludeInputAria, { n: i + 1 })} value={term} onChange={(e) => onChange({ ...editor, exclude: editor.exclude.map((item, j) => (j === i ? e.target.value : item)) })} />
            <button className="ghost sm" aria-label={t(q.removeExcludeAria, { n: i + 1 })} onClick={() => onChange({ ...editor, exclude: editor.exclude.filter((_, j) => j !== i) })}>{msg.common.delete}</button>
          </div>
          <Reason text={reasonFor(draft, "exclude", term)} />
        </div>
      ))}
      <button className="ghost sm" onClick={() => onChange({ ...editor, exclude: [...editor.exclude, ""] })}>{q.addExcludeBtn}</button>
    </section>
  );
}

function GlossaryRows({ editor, onChange }: { editor: Editor; onChange: (e: Editor) => void }) {
  const { msg, t } = useI18n();
  const q = msg.topicQuery;
  const set = (i: number, field: "term" | "translation" | "definition", value: string) =>
    onChange({ ...editor, glossary: editor.glossary.map((row, j) => (j === i ? { ...row, [field]: value } : row)) });
  return (
    <section className="query-block">
      <h2 className="block-title">{q.glossaryTitle}</h2>
      <p className="tag">{q.glossaryDesc}</p>
      {editor.glossary.map((row, i) => (
        <div className="query-row" key={i}>
          <div className="query-fields glossary">
            <input className="field" aria-label={t(q.glossarySourceAria, { n: i + 1 })} value={row.term} onChange={(e) => set(i, "term", e.target.value)} placeholder={q.glossarySourcePlaceholder} />
            <input className="field" aria-label={t(q.glossaryTranslationAria, { n: i + 1 })} value={row.translation} onChange={(e) => set(i, "translation", e.target.value)} placeholder={q.glossaryTranslationPlaceholder} />
            <input className="field" aria-label={t(q.glossaryDefAria, { n: i + 1 })} value={row.definition} onChange={(e) => set(i, "definition", e.target.value)} placeholder={q.glossaryDefPlaceholder} />
            <button className="ghost sm" aria-label={t(q.removeGlossaryAria, { n: i + 1 })} onClick={() => onChange({ ...editor, glossary: editor.glossary.filter((_, j) => j !== i) })}>{msg.common.delete}</button>
          </div>
        </div>
      ))}
      <button className="ghost sm" onClick={() => onChange({ ...editor, glossary: [...editor.glossary, { term: "", translation: "", definition: "" }] })}>{q.addGlossaryBtn}</button>
    </section>
  );
}

function initialEditor(view: DraftView): Editor {
  // 还没有检索词时直接用草稿；已有检索词时保留现状，由“用草稿替换”显式切换
  return view.draft && !view.stale && view.current.include.length === 0 ? draftEditor(view.draft) : editorFrom(view.current, view.glossary);
}

function SuggestedVenues({ venues }: { venues: SuggestedVenue[] | undefined }) {
  const { msg, t } = useI18n();
  const q = msg.topicQuery;
  if (!venues?.length) return null;
  return (
    <section className="query-block">
      <h2 className="block-title">{q.suggestedVenuesTitle}</h2>
      <p className="tag">{q.suggestedVenuesDesc}</p>
      <div className="query-row" style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {venues.map((item) => (
          <span key={`${item.venue}-${item.issn ?? ""}`} className="badge b-state">
            {t(q.venuePapersBadge, { venue: item.venue, n: item.count })}{item.issn ? ` (${item.issn})` : ""}{item.matched_sets.length > 0 ? t(q.venueAlreadyIn, { sets: item.matched_sets.join(q.seedsJoiner) }) : ""}
          </span>
        ))}
      </div>
    </section>
  );
}

export function QueryTab({ topicId, active, onSaved }: { topicId: string; active: boolean; onSaved: (status: string) => void }) {
  const { ui, msg, t } = useI18n();
  const q = msg.topicQuery;
  const draftUpdatedRef = useRef(q.draftUpdatedNotice);
  draftUpdatedRef.current = q.draftUpdatedNotice;
  const uiRef = useRef(ui);
  uiRef.current = ui;
  const draftFailedRef = useRef(q.draftFailed);
  draftFailedRef.current = q.draftFailed;
  const toast = useToast();
  const requireModel = useModelSetup();
  const [viewState, reload] = useAsync(() => topicApi.draft(topicId), [topicId]);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [dirty, setDirty] = useState(false);
  const [plan, setPlan] = useState<DraftPreview | null>(null);
  const [busy, setBusy] = useState<"preview" | "start" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [startError, setStartError] = useState<string | null>(null);
  const errorLine = useRef<HTMLDivElement>(null);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  const drafted = useCallback((draft: QueryDraft | null) => {
    // 研究者已经改过的内容不覆盖，留给“用草稿替换”
    if (draft && !dirtyRef.current) setEditor(draftEditor(draft));
    else if (draft) toast(draftUpdatedRef.current);
    reload();
  }, [reload, toast]);
  const { job, drafting, lost, track } = useDraftJob(topicId, drafted);
  const counts = useTermCounts(topicId);
  useEffect(() => { if (viewState.state === "ready" && editor === null) setEditor(initialEditor(viewState.data)); }, [viewState, editor]);
  useEffect(() => { if (error) errorLine.current?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [error]);
  const edit = (next: Editor) => { setEditor(next); setDirty(true); };

  const preview = async () => {
    setBusy("preview"); setError(null);
    try { setPlan(await topicApi.previewDraft(topicId)); }
    catch (cause) { setError(cause instanceof Error ? queryError(cause.message, ui) : q.previewFailed); }
    finally { setBusy(null); }
  };
  const start = async (chosen: DraftPreview) => {
    setBusy("start"); setStartError(null);
    try { track(await topicApi.startDraft(topicId, chosen.plan_hash)); setPlan(null); }
    catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "draft", () => void start(chosen));
      else setStartError(cause instanceof Error ? queryError(cause.message, uiRef.current) : q.submitFailed);
    } finally { setBusy(null); }
  };
  // 用上传的文档新建的课题：进来后直接起草，不用再点“让模型起草”（ADR 0012）
  useEffect(() => {
    if (!takeAutoDraft(topicId)) return;
    setBusy("preview");
    topicApi.previewDraft(topicId).then(
      (chosen) => { setBusy(null); void start(chosen); },
      (cause: unknown) => { setBusy(null); setError(cause instanceof Error ? queryError(cause.message, uiRef.current) : draftFailedRef.current); },
    );
  // 只在进入页面时检查一次；标记用过即删，严格模式下第二次执行拿不到标记
  }, [topicId]);
  const savedMessages: Record<string, string> = {
    active: q.savedActive,
    paused: q.savedPaused,
    new: q.savedNew,
  };
  const save = async () => {
    if (!editor) return;
    const { body, error: invalid } = queryBody(editor, ui);
    if (!body) { setError(invalid); return; }
    setBusy("save"); setError(null);
    try {
      const saved = await topicApi.saveQuery(topicId, body);
      toast(!active && saved.status === "active" ? q.savedEnabledNotice : savedMessages[saved.status] ?? q.savedNew);
      setDirty(false); reload(); onSaved(saved.status);
    } catch (cause) {
      setError(cause instanceof Error ? queryError(cause.message, ui) : q.saveFailed);
    } finally { setBusy(null); }
  };

  if (viewState.state === "loading" || (viewState.state === "ready" && editor === null)) return <div className="view-msg"><Wait>{q.loadingQuery}</Wait></div>;
  if (viewState.state === "error") return <div className="view-msg">{viewState.message}</div>;
  const view = viewState.data;
  const draft = view.draft && !view.stale ? view.draft : null;
  const empty = view.current.include.length === 0;
  return (
    <>
      {drafting && <div className="pcard" role="status" style={{ marginBottom: 12 }}>{lost ? q.draftingLost : <Wait noRole>{t(q.draftingRunning, { jobText: jobText("pending", null, ui) })}</Wait>}</div>}
      {!drafting && job?.status === "dead" && <div className="degraded" role="alert" style={{ marginBottom: 12 }}>{jobText(job.status, job.last_error, ui)}</div>}
      <div className="pcard" style={{ marginBottom: 16 }}>
        <div className="pcard-top">
          <div style={{ flex: 1 }} className="pcard-by">
            {empty && !draft ? q.noTermsPrompt
              : view.stale ? q.staleDraftPrompt
                : draft ? t(q.draftMetaPrompt, { model: draft.model, date: draft.created_at.slice(0, 10) }) : q.editTermsPrompt}
          </div>
          {draft && (!empty || dirty) && <button className="ghost sm" onClick={() => { setEditor(draftEditor(draft)); setDirty(true); }}>{q.replaceWithDraftBtn}</button>}
          <button className={empty && !draft ? "primary" : "ghost"} disabled={busy !== null || drafting} onClick={() => void preview()}>
            {busy === "preview" ? <Wait inButton>{q.preparingBtn}</Wait> : drafting ? <Wait inButton>{q.draftingBtn}</Wait> : empty && !draft ? q.letModelDraftBtn : q.redraftBtn}
          </button>
        </div>
        {draft?.warnings.map((w) => <p key={w} className="tag">{w}</p>)}
      </div>
      {editor && <TermRows editor={editor} draft={draft} counts={counts} onChange={edit} />}
      {editor && <GlossaryRows editor={editor} onChange={edit} />}
      <SuggestedVenues venues={view.suggested_venues} />
      <div ref={errorLine} className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
      <div className="dialog-actions" style={{ justifyContent: "flex-start" }}>
        <button className="primary" disabled={busy !== null || !editor} onClick={() => void save()}>{busy === "save" ? <Wait inButton>{q.savingBtn}</Wait> : active ? msg.common.save : q.saveAndEnableBtn}</button>
        {!active && <span className="tag">{q.autoEnableHint}</span>}
      </div>
      {plan && <ConfirmDraft plan={plan} busy={busy === "start"} error={startError} onStart={() => void start(plan)} onClose={() => { setPlan(null); setStartError(null); }} />}
    </>
  );
}
