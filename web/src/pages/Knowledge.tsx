import { ArrowUpRight, NotebookPen } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { reviewBar } from "../knowledgeBase";
import { paperPageLink } from "../pageLink";
import { navigate, paths, useQueryField } from "../router";
import type { Mastery } from "../types";
import { SpaLink, UserText } from "../ui";
import { useAsync } from "../useAsync";
import { useIndicator, usePaneSlide } from "../useMotion";
import { KnowledgePending } from "./KnowledgePending";
import { MyConcepts } from "./MyConcepts";

export const LEVELS: Record<Mastery, string> = { 0: "没见过", 1: "见过", 2: "能解释", 3: "能应用" };
type Tab = "concepts" | "notes";
const TAB_ORDER: Tab[] = ["concepts", "notes"];

import type { ReviewSummary } from "../knowledgeBase";

function ReviewBar({ summary }: { summary: ReviewSummary | null }) {
  if (!summary) return null;
  const bar = reviewBar(summary);
  return (
    <div className={`review-bar rb-${bar.kind}`} role="status">
      <span className="rb-text">{bar.text}</span>
      {bar.kind === "due" && <button className="primary sm" onClick={() => navigate(paths.review)}>开始复习</button>}
    </div>
  );
}

function Notes() {
  const [loaded] = useAsync((signal?: AbortSignal) => api.notes(signal), []);
  const [query, setQuery] = useQueryField<string>("notes", "");
  if (loaded.state === "loading") return <div className="skeleton" aria-busy aria-label="正在加载笔记" />;
  if (loaded.state === "error") return <div className="view-msg">{loaded.message}</div>;
  const q = query.trim().toLowerCase();
  const shown = loaded.data.filter(({ annotation: a, paper_title }) =>
    !q || `${a.quote ?? ""} ${a.body ?? ""} ${paper_title}`.toLowerCase().includes(q));
  if (loaded.data.length === 0) {
    return <div className="empty"><span className="ico"><NotebookPen size={20} aria-hidden /></span><h2>还没有笔记</h2><p>读论文时选中文字，点“记”就能高亮或写笔记；问答也可以存成笔记。它们都会汇总到这里。</p></div>;
  }
  return (
    <div>
      <div className="filters">
        <input className="field" type="search" placeholder="查笔记" aria-label="查笔记" value={query} onChange={(e) => setQuery(e.target.value)} />
        <span className="tag">{shown.length} 条</span>
      </div>
      {shown.length === 0 && <div className="empty"><p>没有符合条件的笔记。</p></div>}
      {shown.map(({ annotation: a, paper_title }) => (
        <div className="note-item" key={a.id} data-workspace-anchor={a.id}>
          <div className="from">
            <SpaLink className="link" href={paperPageLink(a.paper_id, a.page)}>《{paper_title}》{a.page !== null ? ` · 第 ${a.page + 1} 页` : ""}<ArrowUpRight size={12} aria-hidden /></SpaLink>
          </div>
          {a.quote && <blockquote className="author">“{a.quote}”</blockquote>}
          {a.body && <UserText text={a.body} />}
        </div>
      ))}
    </div>
  );
}

export function Knowledge() {
  const { msg, ui } = useI18n();
  const [tab, setTab] = useQueryField<Tab>("tab", "concepts", TAB_ORDER, "push");
  const [version, setVersion] = useState(0);
  const bump = () => setVersion((v) => v + 1);
  const [summaryState] = useAsync((signal?: AbortSignal) => api.knowledgeSummary(signal), [version]);
  const summary = summaryState.state === "ready" ? summaryState.data : null;
  const firstUse = summary !== null && summary.learning + summary.mastered === 0 && summary.pending > 0;
  const tabsRef = useIndicator<HTMLDivElement>();
  const panesRef = usePaneSlide<HTMLDivElement>(TAB_ORDER, tab);
  const tabs: [Tab, string][] = [["concepts", ui === "en" ? "Concepts" : "概念"], ["notes", msg.reader.tabNotes]];
  return (
    <div className="screen-in">
      <div className="screen-head">
        <h1>{msg.knowledge.title}</h1><span className="sub">{msg.knowledge.subtitle}</span>
        <SpaLink className="ghost head-action" href={`${paths.settings}#export`}>{ui === "en" ? "Export Markdown" : "导出 Markdown"}</SpaLink>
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
