import { ArrowUpRight, Check, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { answerNote, RATING_LABEL, RATINGS, type Rating } from "../guidance";
import {
  promptTitle, RATING_KEYS, RATING_MEANING, tally,
  type RecallView, type ReviewItem, type ReviewSession as Session,
} from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { navigate, paths } from "../router";
import { AuthorQuote, ModelText, SpaLink, UserText, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";
import { RecallFeedback } from "./RecallFeedback";

type Result = Rating | "skipped";

function typing(target: EventTarget | null): boolean {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement;
}

function Reference({ item }: { item: ReviewItem }) {
  const { prompt } = item;
  const title = (paperId: string) => item.paper_titles[paperId] ?? "";
  if (prompt.form === "recognize" && prompt.definition) {
    return (
      <>
        <div className="lbl">答案：{item.name}</div>
        <AuthorQuote quote={prompt.definition.quote ?? ""} page={prompt.definition.page} />
      </>
    );
  }
  if (prompt.reference === "user") {
    return (
      <>
        <div className="lbl"><span className="badge b-user">你</span>你当时写的</div>
        {prompt.answers.map((answer) => (
          <div key={answer.card_id} className="kanswer">
            <UserText text={answer.text} />
            {answerNote(answer.verdict, answer.overall) && <div className={`tag ${answer.verdict === "misunderstood" ? "warn-text" : ""}`}>{answerNote(answer.verdict, answer.overall)}</div>}
            <div className="tag">《{title(answer.paper_id)}》</div>
          </div>
        ))}
      </>
    );
  }
  if (prompt.reference === "author" && prompt.definition) {
    return (
      <>
        <div className="lbl">论文里的定义 · 《{title(prompt.definition.paper_id)}》</div>
        <AuthorQuote quote={prompt.definition.quote ?? ""} page={prompt.definition.page} />
      </>
    );
  }
  if (prompt.reference === "model" && prompt.model_text) {
    return <><div className="lbl">导读里的讲解</div><ModelText text={prompt.model_text} /></>;
  }
  return <div className="tag">还没有现成的参照，回原文看看这个概念是怎么用的。</div>;
}

function Card({ item, index, total, saving, onRate, onSkip }: {
  item: ReviewItem; index: number; total: number; saving: boolean;
  onRate: (rating: Rating, cardId?: string) => void; onSkip: (action: "known" | "dismiss") => void;
}) {
  const toast = useToast();
  const [draft, setDraft] = useState(item.recall?.card.text ?? "");
  const [revealed, setRevealed] = useState(item.recall !== null);
  const [recall, setRecall] = useState<RecallView | null>(item.recall);
  const [storing, setStoring] = useState(false);
  const inFlight = useRef(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const reveal = async () => {
    if (inFlight.current || saving) return;
    inFlight.current = true;
    setStoring(true);
    try {
      if (draft.trim()) setRecall(await api.saveRecall(item.concept_id, item.review_key, draft));
      setRevealed(true);
      area.current?.blur();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "回忆没有保存成功，请重试");
    } finally {
      inFlight.current = false;
      setStoring(false);
    }
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const write = typing(event.target);
      if (!revealed && ((event.key === " " && !write) || (event.key === "Enter" && (event.metaKey || event.ctrlKey)))) {
        event.preventDefault();
        void reveal();
      }
      if (revealed && !saving && !storing && RATING_KEYS[event.key] && !write) onRate(RATING_KEYS[event.key], recall?.card.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [revealed, saving, storing, onRate, recall, draft]);
  const source = item.prompt.source;
  return (
    <div className="rs-card">
      <div className="tag">第 {index + 1} / {total} 个</div>
      <h2 className="rs-q">{promptTitle(item)}</h2>
      {item.prompt.form === "recognize" && item.prompt.prompt && <blockquote className="author rs-masked">{item.prompt.prompt}</blockquote>}
      <label className="sr-only" htmlFor="recall">先写下你记得的</label>
      <textarea id="recall" ref={area} className="usernote" value={draft} onChange={(e) => setDraft(e.target.value)}
        placeholder="先写下你记得的，写不出来也没关系" maxLength={2000} readOnly={revealed || storing} />
      {!revealed && (
        <div className="row">
          <button className="primary sm" disabled={storing || saving} onClick={() => void reveal()}>{storing ? "正在保存…" : "看参照"}</button>
          <span className="tag">看参照时保存回忆，不调用模型</span>
          <span className="tag"><kbd>空格</kbd>（不在输入框里时）或 <kbd>⌘/Ctrl</kbd>+<kbd>Enter</kbd></span>
        </div>
      )}
      {revealed && (
        <div className="rs-ref">
          <Reference item={item} />
          {recall && <RecallFeedback view={recall} name={item.name} onChange={setRecall} disabled={saving} />}
          <div className="lbl">和刚才想起来的比一比</div>
          <div className="rs-rate" role="group" aria-label="自评">
            {RATINGS.map((rating, n) => (
              <button key={rating} className="ghost rs-rating" disabled={saving || storing} onClick={() => onRate(rating, recall?.card.id)}>
                <b><kbd>{n + 1}</kbd> {RATING_LABEL[rating]}</b>
                <span>{RATING_MEANING[rating]}</span>
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="rs-side">
        {source && <SpaLink className="link" href={paperPageLink(source.paper_id, source.page)}>回到原文<ArrowUpRight size={12} aria-hidden /></SpaLink>}
        {item.level < 2 && <button className="link-btn" disabled={saving} onClick={() => onSkip("known")}>已懂</button>}
        <button className="link-btn" disabled={saving} onClick={() => onSkip("dismiss")}>不再复习这个</button>
      </div>
    </div>
  );
}

function Summary({ results }: { results: Result[] }) {
  const [summary] = useAsync((signal?: AbortSignal) => api.knowledgeSummary(signal), []);
  const counts = tally(results);
  return (
    <div className="rs-card rs-done">
      {results.length > 0 && <div className="done-mark" aria-hidden><Check size={26} strokeWidth={2.5} /></div>}
      <h2 className="rs-q">{results.length > 0 ? "这一轮复习做完了" : "现在没有要复习的概念"}</h2>
      {results.length > 0 && (
        <p>{RATINGS.map((r) => `${RATING_LABEL[r]} ${counts[r]}`).join(" · ")}{counts.skipped > 0 ? ` · 跳过 ${counts.skipped}` : ""}</p>
      )}
      {summary.state === "ready" && <p className="tag">明天有 {summary.data.tomorrow} 个要复习{summary.data.due > 0 ? `，现在还有 ${summary.data.due} 个` : ""}。</p>}
      <div className="row" style={{ justifyContent: "center" }}>
        <button className="primary sm" onClick={() => navigate(paths.knowledge)}>回到知识库</button>
      </div>
    </div>
  );
}

function Run({ session }: { session: Session }) {
  const toast = useToast();
  const [results, setResults] = useState<Result[]>([]);
  const [saving, setSaving] = useState(false);
  const item = session.items[results.length];
  const record = async (result: Result, save: () => Promise<unknown>) => {
    setSaving(true);
    try {
      await save();
      setResults((items) => [...items, result]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能记下，请重试");
    } finally {
      setSaving(false);
    }
  };
  if (!item) return <Summary results={results} />;
  const rate = (rating: Rating, cardId?: string) => void record(rating, () => api.rateReview(item.concept_id, rating, cardId));
  const skip = (action: "known" | "dismiss") => void record("skipped", () =>
    action === "known" ? api.setMastery(item.concept_id, 2) : api.setStance(item.concept_id, "dismiss"));
  return <Card key={item.concept_id} item={item} index={results.length} total={session.items.length} saving={saving} onRate={rate} onSkip={skip} />;
}

export function ReviewSession() {
  const [loaded] = useAsync((signal?: AbortSignal) => api.reviewSession(signal), []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector(".modal")) return;
      if (typing(event.target)) {
        (event.target as HTMLElement).blur();
        return;
      }
      navigate(paths.knowledge);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <main className="rs" aria-label="复习">
      <header className="rs-head">
        <b>复习</b>
        <span className="tag">自评不调用模型</span>
        <button className="ghost rs-close" aria-label="退出复习（Esc），已完成的复习已保存" title="退出复习（Esc），已完成的复习已保存" onClick={() => navigate(paths.knowledge)}><X size={16} aria-hidden /></button>
      </header>
      {loaded.state === "loading" && <div className="view-msg"><Wait>正在准备复习…</Wait></div>}
      {loaded.state === "error" && <div className="view-msg" role="alert">{loaded.message}</div>}
      {loaded.state === "ready" && <Run session={loaded.data} />}
    </main>
  );
}
