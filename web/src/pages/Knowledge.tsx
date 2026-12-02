import { ArrowUpRight, NotebookPen } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { reviewBar, type ReviewSummary } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { navigate, paths, useQueryField } from "../router";
import { SpaLink, UserText } from "../ui";
import { useAsync } from "../useAsync";
import { useIndicator, usePaneSlide } from "../useMotion";
import { KnowledgePending } from "./KnowledgePending";
import { MyConcepts } from "./MyConcepts";

type Tab = "concepts" | "notes";
const TAB_ORDER: Tab[] = ["concepts", "notes"];

function ReviewBar({ summary }: { summary: ReviewSummary | null }) {
  const { msg, ui } = useI18n();
  if (!summary) return null;
  const bar = reviewBar(summary, new Date(), ui);
  return (
    <div className={`review-bar rb-${bar.kind}`} role="status">
      <span className="rb-text">{bar.text}</span>
      {bar.kind === "due" && <button className="primary sm" onClick={() => navigate(paths.review)}>{msg.knowledge.startReviewBtn}</button>}
    </div>
  );
}

function Notes() {
  const { msg, t } = useI18n();
  const [loaded] = useAsync((signal?: AbortSignal) => api.notes(signal), []);
  const [query, setQuery] = useQueryField<string>("notes", "");
  if (loaded.state === "loading") return <div className="skeleton" aria-busy aria-label={msg.knowledge.loadingNotesAria} />;
  if (loaded.state === "error") return <div className="view-msg">{loaded.message}</div>;
  const q = query.trim().toLowerCase();
  const shown = loaded.data.filter(({ annotation: a, paper_title }) =>
    !q || `${a.quote ?? ""} ${a.body ?? ""} ${paper_title}`.toLowerCase().includes(q));
  if (loaded.data.length === 0) {
    return (
      <div className="empty">
        <span className="ico"><NotebookPen size={20} aria-hidden /></span>
        <h2>{msg.knowledge.emptyNotesTitle}</h2>
        <p>{msg.knowledge.emptyNotesBody}</p>
      </div>
    );
  }
  return (
    <div>
      <div className="filters">
        <input className="field" type="search" placeholder={msg.knowledge.searchNotesPlaceholder} aria-label={msg.knowledge.searchNotesPlaceholder} value={query} onChange={(e) => setQuery(e.target.value)} />
        <span className="tag">{t(msg.knowledge.notesCount, { n: shown.length })}</span>
      </div>
      {shown.length === 0 && <div className="empty"><p>{msg.knowledge.noMatchingNotes}</p></div>}
      {shown.map(({ annotation: a, paper_title }) => (
        <div className="note-item" key={a.id} data-workspace-anchor={a.id}>
          <div className="from">
            <SpaLink className="link" href={paperPageLink(a.paper_id, a.page)}>
              {a.page !== null ? t(msg.knowledge.paperPageCompact, { title: paper_title, page: a.page + 1 }) : t(msg.knowledge.paperWrap, { title: paper_title })}
              <ArrowUpRight size={12} aria-hidden />
            </SpaLink>
          </div>
          {a.quote && <blockquote className="author">{t(msg.canvas.quoteWrap, { quote: a.quote })}</blockquote>}
          {a.body && <UserText text={a.body} />}
        </div>
      ))}
    </div>
  );
}

export function Knowledge() {
  const { msg } = useI18n();
  const [tab, setTab] = useQueryField<Tab>("tab", "concepts", TAB_ORDER, "push");
  const [version, setVersion] = useState(0);
  const bump = () => setVersion((v) => v + 1);
  const [summaryState] = useAsync((signal?: AbortSignal) => api.knowledgeSummary(signal), [version]);
  const summary = summaryState.state === "ready" ? summaryState.data : null;
  const firstUse = summary !== null && summary.learning + summary.mastered === 0 && summary.pending > 0;
  const tabsRef = useIndicator<HTMLDivElement>();
  const panesRef = usePaneSlide<HTMLDivElement>(TAB_ORDER, tab);
  const tabs: [Tab, string][] = [["concepts", msg.knowledge.tabConcepts], ["notes", msg.reader.tabNotes]];
  return (
    <div className="screen-in">
      <div className="screen-head">
        <h1>{msg.knowledge.title}</h1><span className="sub">{msg.knowledge.subtitle}</span>
        <SpaLink className="ghost head-action" href={`${paths.settings}#export`}>{msg.knowledge.exportMarkdown}</SpaLink>
      </div>
      <ReviewBar summary={summary} />
      <div className="subtabs" role="tablist" ref={tabsRef}>
        {tabs.map(([key, text]) => <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{text}</button>)}
      </div>
      <div ref={panesRef}>
        {tab === "concepts" && (
          <>
            <KnowledgePending version={version} firstUse={firstUse} onChanged={bump} />
            <MyConcepts version={version} onChanged={bump} />
          </>
        )}
        {tab === "notes" && <Notes />}
      </div>
    </div>
  );
}
