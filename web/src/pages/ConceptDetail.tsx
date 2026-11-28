import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { answerNote, dueLabel, RATING_LABEL } from "../guidance";
import { useI18n } from "../i18n";
import { ROLE_LABEL, STATUS_LABEL, translation, type Appearance, type PersonalDetail } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import type { Mastery } from "../types";
import { SpaLink, UserText, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { MergeList, Related } from "./ConceptLinks";
import { LEVELS } from "./Knowledge";
import { SavedRecall } from "./RecallFeedback";

const ORDER: Mastery[] = [0, 1, 2, 3];

function Definitions({ items }: { items: Appearance[] }) {
  const defined = items.filter((item) => item.definition);
  if (defined.length === 0) return <div className="tag">论文里没有找到核验过的定义。</div>;
  return (
    <div className="kdefs">
      {defined.map((item) => (
        <blockquote key={item.paper_id} className="author">
          <span className="badge b-author">作者原话</span> “{item.definition}”
          <div className="tag kdef-src">
            <SpaLink className="link" href={paperPageLink(item.paper_id, item.page)}>《{item.title}》第 {item.page + 1} 页<ArrowUpRight size={12} aria-hidden /></SpaLink>
            {item.stale && " · 来源版本已更新"}
          </div>
        </blockquote>
      ))}
    </div>
  );
}

function Level({ detail, onChanged }: { detail: PersonalDetail; onChanged: () => void }) {
  const toast = useToast();
  const setLevel = async (level: Mastery) => {
    try {
      await api.setMastery(detail.concept_id, level);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
    }
  };
  return (
    <>
      <div className="lbl">掌握程度（系统评价，可以改）</div>
      <div className="seg" role="group" aria-label="掌握程度">
        {ORDER.map((n) => <button key={n} aria-pressed={detail.mastery.level === n} onClick={() => void setLevel(n)}>{LEVELS[n]}</button>)}
      </div>
      <div className="tag" style={{ marginTop: 4 }}>
        {detail.mastery.overridden ? "你改过等级。" : "写过的回答经评价正确才算“能解释”以上；复习自评不会单独升到“能解释”。"}
      </div>
    </>
  );
}

function NoteEditor({ detail, onChanged }: { detail: PersonalDetail; onChanged: () => void }) {
  const toast = useToast();
  const { msg } = useI18n();
  const initial = detail.user_note?.body ?? "";
  const [draft, setDraft] = useState(initial);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDraft(detail.user_note?.body ?? "");
  }, [detail.concept_id, detail.user_note?.body]);

  const save = async (nextBody: string) => {
    if (saving) return;
    setSaving(true);
    try {
      await api.saveConceptNote(detail.concept_id, nextBody);
      toast(nextBody.trim() ? msg.knowledge.noteSaved : msg.knowledge.noteCleared);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存笔记，请重试");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="lbl"><span className="badge b-user">你</span>{msg.knowledge.noteTitle}</div>
      <textarea
        className="field"
        rows={3}
        value={draft}
        placeholder={msg.knowledge.notePlaceholder}
        disabled={saving}
        onChange={(e) => setDraft(e.target.value)}
      />
      <div className="row" style={{ marginTop: 6, gap: 6 }}>
        <button type="button" className="primary sm" disabled={saving || draft === initial} onClick={() => void save(draft)}>
          {msg.knowledge.noteSave}
        </button>
        {initial.trim() && (
          <button type="button" className="ghost sm" disabled={saving} onClick={() => { setDraft(""); void save(""); }}>
            {msg.knowledge.noteClear}
          </button>
        )}
      </div>
    </>
  );
}

function Body({ detail, onSelect, onChanged }: { detail: PersonalDetail; onSelect: (id: string) => void; onChanged: () => void }) {
  const zh = translation(detail);
  return (
    <>
      <h3>{detail.name}</h3>
      <div className="z">{zh && `${zh} · `}{STATUS_LABEL[detail.status]}{detail.mastery.due_at && ` · ${dueLabel(detail.mastery.due_at)}`}</div>
      <ConceptStance conceptId={detail.concept_id} status={detail.status} name={detail.name} onChanged={onChanged} />
      <Level detail={detail} onChanged={onChanged} />
      <NoteEditor detail={detail} onChanged={onChanged} />
      <div className="lbl">各篇论文的定义</div>
      <Definitions items={detail.appearances} />
      <div className="lbl"><span className="badge b-user">你</span>你写过的话</div>
      {detail.answers.length > 0
        ? detail.answers.map((answer) => (
          <div key={answer.card_id} className="kanswer">
            <UserText text={answer.text} />
            {answerNote(answer.verdict, answer.overall) && <div className={`tag ${answer.verdict === "misunderstood" ? "warn-text" : ""}`}>{answerNote(answer.verdict, answer.overall)}</div>}
            <div className="tag">回答“{answer.question}” · <SpaLink className="link" href={paperPageLink(answer.paper_id, null)}>《{answer.paper_title}》</SpaLink></div>
            {answer.is_recall && <SavedRecall cardId={answer.card_id} name={detail.name} onChanged={onChanged} />}
          </div>
        ))
        : <div className="tag">还没有写过。读到相关论文时回答导读里的引导问题，就会记在这里。</div>}
      <Related related={detail.related} merged={detail.merged} onSelect={onSelect} onChanged={onChanged} />
      {detail.merges.length > 0 && <MergeList merges={detail.merges} title="可能是同一个概念" onChanged={onChanged} />}
      <div className="lbl">出现在</div>
      <ul className="kappear">
        {detail.appearances.map((item) => (
          <li key={item.paper_id}>
            <SpaLink className="link" href={paperPageLink(item.paper_id, item.page)}>《{item.title}》第 {item.page + 1} 页</SpaLink>
            <span className="tag"> · {ROLE_LABEL[item.role]}{item.read ? "" : " · 还没读"}</span>
          </li>
        ))}
      </ul>
      <div className="lbl">复习记录</div>
      {detail.reviews.length > 0
        ? <ul className="kappear">{detail.reviews.map((r) => <li key={r.created_at} className="tag">{new Date(r.created_at).toLocaleDateString("zh-CN")} · {RATING_LABEL[r.rating]}</li>)}</ul>
        : <div className="tag">还没有复习过。</div>}
    </>
  );
}

export function ConceptDetail({ conceptId, onSelect, onChanged }: { conceptId: string; onSelect: (id: string) => void; onChanged: () => void }) {
  const [loaded, reload] = useAsync((signal?: AbortSignal) => api.personalConcept(conceptId, signal), [conceptId]);
  const changed = () => { reload(); onChanged(); };
  return (
    <aside className="panel-card detail kdetail" aria-label="概念详情">
      {loaded.state === "loading" && <div className="skeleton" aria-busy aria-label="正在加载概念详情" />}
      {loaded.state === "error" && <div className="view-msg">{loaded.message}</div>}
      {loaded.state === "ready" && <Body detail={loaded.data} onSelect={onSelect} onChanged={changed} />}
    </aside>
  );
}
