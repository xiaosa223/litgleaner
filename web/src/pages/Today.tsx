// 今天：现在该做什么。课题调研 → 继续读 → 今日复习 → 新推荐 → 待读；什么都没有时给出两个入口（第 12.8、15.5 节）。
import { CloudOff, Coffee, Compass, FileText, RotateCw } from "lucide-react";
import { HomeSurvey } from "../HomeSurvey";
import { Recommendations } from "../Recommendations";
import { PaperCard } from "../PaperCard";
import { api } from "../api";
import { useI18n, type UILanguage } from "../i18n";
import { navigate, paths } from "../router";
import type { Inbox } from "../types";
import { useAsync, type Async } from "../useAsync";
import { Wait } from "../Wait";

const QUEUE_LIMIT = 3;

function Welcome({ onAdd }: { onAdd: () => void }) {
  const { msg, ui, reading, setLanguage } = useI18n();
  const pickUi = (nextUi: UILanguage) => {
    const nextReading = reading === ui ? nextUi : reading;
    void setLanguage(nextUi, nextReading);
  };
  return (
    <>
      <div className="row" style={{ gap: 8, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", marginTop: -8, marginBottom: 8 }}>
        <p className="sub" style={{ color: "var(--muted)", margin: 0 }}>{msg.today.onboardingHint}</p>
        <div className="seg" role="group" aria-label={msg.settings.uiLanguageTitle}>
          <button type="button" aria-pressed={ui === "zh-CN"} onClick={() => pickUi("zh-CN")}>{msg.today.languageToggleZh}</button>
          <button type="button" aria-pressed={ui === "en"} onClick={() => pickUi("en")}>{msg.today.languageToggleEn}</button>
        </div>
      </div>
      <div className="welcome">
        <button className="choice" onClick={onAdd}>
          <span className="ico"><FileText size={19} aria-hidden /></span>
          <b>{msg.today.addPaper}</b>
          <span>{msg.today.emptyBody}</span>
        </button>
        <button className="choice" onClick={() => navigate(`${paths.topics}#new`)}>
          <span className="ico"><Compass size={19} aria-hidden /></span>
          <b>{msg.today.newTopic}</b>
          <span>{msg.topics.emptyBody}</span>
        </button>
      </div>
    </>
  );
}

export function Today({ inbox, reload, onAdd }: { inbox: Async<Inbox>; reload: () => void; onAdd: () => void }) {
  const { ui, reading, msg, t, setLanguage } = useI18n();
  const [review] = useAsync((signal?: AbortSignal) => api.knowledgeSummary(signal), []);
  const now = new Date();
  const locale = ui === "en" ? "en-US" : "zh-CN";
  const date = `${now.toLocaleDateString(locale, { month: "long", day: "numeric" })} · ${now.toLocaleDateString(locale, { weekday: "long" })}`;
  const switchUi = (nextUi: UILanguage) => {
    const nextReading = reading === ui ? nextUi : reading;
    void setLanguage(nextUi, nextReading);
  };
  const head = (
    <div className="screen-head">
      <h1>{msg.today.title}</h1><span className="sub">{date}</span>
      <div className="seg end" role="group" aria-label={msg.settings.uiLanguageTitle}>
        <button type="button" aria-pressed={ui === "zh-CN"} onClick={() => switchUi("zh-CN")}>{msg.today.languageToggleZh}</button>
        <button type="button" aria-pressed={ui === "en"} onClick={() => switchUi("en")}>{msg.today.languageToggleEn}</button>
      </div>
    </div>
  );
  if (inbox.state === "loading") return <div className="screen-in">{head}<div className="view-msg"><Wait>{msg.common.loading}</Wait></div></div>;
  if (inbox.state === "error") {
    return (
      <div className="screen-in">{head}
        <div className="empty" role="alert">
          <span className="ico"><CloudOff size={20} aria-hidden /></span>
          <h2>{msg.common.unknownError}</h2>
          <p>{inbox.message}</p>
          <button className="ghost" onClick={reload}><RotateCw size={14} aria-hidden />{msg.common.retry}</button>
        </div>
      </div>
    );
  }
  const { reading: readingList, queued, recommended } = inbox.data;
  const freshTotal = inbox.data.recommendation_total;
  const due = review.state === "ready" ? review.data.due : 0;
  const nothing = readingList.length + queued.length + recommended.length === 0;

  const reviewCard = due > 0 && (
    <section>
      <h2 className="block-title">{msg.knowledge.title}</h2>
      <div className="pcard">
        <div className="pcard-top">
          <div className="pcard-title" style={{ font: "600 15px var(--sans)" }}>{t(msg.today.dueReviewTitle, { n: due })}</div>
        </div>
        <div className="pcard-actions">
          <button className="primary sm" onClick={() => navigate(paths.review)}>{msg.today.dueReviewAction}</button>
        </div>
      </div>
    </section>
  );

  return (
    <div className="screen-in">
      {head}
      <div className="today-grid">
      <aside className="today-side">
        <HomeSurvey hideEmpty={nothing} />
        {reviewCard}
      </aside>
      <div className="today-main">
      {nothing && <Welcome onAdd={onAdd} />}
      {readingList.length > 0 && (
        <section>
          <h2 className="block-title">{msg.library.statusReading}</h2>
          {readingList.map((item) => <PaperCard key={item.paper_id} item={item} onChange={reload} />)}
        </section>
      )}
      {freshTotal > 0 && (
        <section>
          <h2 className="block-title">{t(msg.today.newRecommendationsHeading, { n: freshTotal })}</h2>
          <Recommendations firstPage={recommended} total={freshTotal} reload={reload} />
        </section>
      )}
      {queued.length > 0 && (
        <section>
          <h2 className="block-title">
            {msg.library.statusQueued} {queued.length}
            {queued.length >= 10 && <span className="tag" style={{ marginLeft: 8, fontWeight: 400 }}>{t(msg.today.backlogReminder, { n: queued.length })}</span>}
            {queued.length > QUEUE_LIMIT && <a className="more" onClick={() => navigate(`${paths.library}?status=queued`)}>{msg.today.backlogViewAction}</a>}
          </h2>
          {queued.slice(0, QUEUE_LIMIT).map((item) => <PaperCard key={item.paper_id} item={item} onChange={reload} />)}
        </section>
      )}
      {!nothing && freshTotal === 0 && reading.length === 0 && queued.length === 0 && (
        <div className="empty"><span className="ico"><Coffee size={20} aria-hidden /></span><h2>{msg.today.allCaughtUpTitle}</h2><p>{msg.today.allCaughtUpBody}</p></div>
      )}
      </div>
      </div>
    </div>
  );
}
