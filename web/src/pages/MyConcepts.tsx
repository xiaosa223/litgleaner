import { GraduationCap } from "lucide-react";
import { useEffect, useState } from "react";
import { useQueryField } from "../router";
import { api } from "../api";
import { dueLabel } from "../guidance";
import { useI18n } from "../i18n";
import {
  conceptStatusLabel, groupLabel, hasMore, kindLabel, translation,
  type Grouping, type MyConceptRow, type MyConceptsPage, type StatusFilter,
} from "../knowledgeBase";
import { useToast } from "../ui";
import { useAsync } from "../useAsync";
import { ConceptDetail } from "./ConceptDetail";
import { MergeSuggestions } from "./ConceptLinks";

const PAGE_SIZE = 40;
const STACKED = "(max-width: 960px)";
const GROUPING_ORDER: Grouping[] = ["recent", "paper", "kind"];

function useDebounced(value: string, delay = 250): string {
  const [current, setCurrent] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setCurrent(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return current;
}

function Card({ row, selected, showPapers, onSelect }: { row: MyConceptRow; selected: boolean; showPapers: boolean; onSelect: () => void }) {
  const { msg, t, ui } = useI18n();
  const { concept } = row;
  const zh = translation(concept);
  return (
    <button className="kcard" aria-pressed={selected} onClick={onSelect}>
      <span className="kcard-name"><b>{concept.name}</b>{zh && <span className="z">{zh}</span>}</span>
      {concept.line && (
        <span className="kcard-line">
          <span className={`badge ${concept.line.authorship === "user" ? "b-user" : "b-author"}`}>{concept.line.authorship === "user" ? msg.nav.hitAuthorship.user : msg.common.authorQuote}</span>
          {concept.line.text}
        </span>
      )}
      <span className="kcard-meta">
        <span className={`stance-now s-${concept.status}`}>{conceptStatusLabel(concept.status, ui)}</span>
        <span>{kindLabel(concept.kind, ui)}</span>
        {concept.due_at && <span>{dueLabel(concept.due_at, new Date(), ui)}</span>}
        {showPapers && concept.papers > 1 && <span>{t(msg.knowledge.papersCount, { n: concept.papers })}</span>}
      </span>
    </button>
  );
}

function Rows({ rows, grouping, selected, onSelect }: {
  rows: MyConceptRow[]; grouping: Grouping; selected: string | null; onSelect: (id: string) => void;
}) {
  const { ui } = useI18n();
  return (
    <div className="kcards">
      {rows.map((row, i) => (
        <div key={`${row.group}:${row.concept.concept_id}`} className="kcard-cell">
          {(i === 0 || rows[i - 1].group !== row.group) && <h3 className="kgroup">{groupLabel(row, grouping, new Date(), ui)}</h3>}
          <Card row={row} selected={selected === row.concept.concept_id} showPapers={grouping === "recent"} onSelect={() => onSelect(row.concept.concept_id)} />
        </div>
      ))}
    </div>
  );
}

function Empty({ page, query, status }: { page: MyConceptsPage; query: string; status: StatusFilter }) {
  const { msg } = useI18n();
  if (query.trim() || status === "dismissed" || page.counts.learning + page.counts.mastered > 0) {
    return <div className="empty"><p>{msg.knowledge.emptyFilter}</p></div>;
  }
  return (
    <div className="empty">
      <span className="ico"><GraduationCap size={20} aria-hidden /></span>
      <h2>{msg.knowledge.emptyTitle}</h2>
      <p>{msg.knowledge.emptyBody}</p>
    </div>
  );
}

export function MyConcepts({ version, onChanged }: { version: number; onChanged: () => void }) {
  const { msg, t } = useI18n();
  const toast = useToast();
  const [status, setStatus] = useQueryField<StatusFilter>("status", "all", ["all", "mastered", "learning", "dismissed"], "push");
  const [grouping, setGrouping] = useQueryField<Grouping>("group", "recent", GROUPING_ORDER, "push");
  const [query, setQuery] = useQueryField<string>("q", "");
  const q = useDebounced(query);
  const [selected, setSelected] = useQueryField<string>("concept", "", undefined, "push");
  const filter = { status, group: grouping, q, offset: 0, limit: PAGE_SIZE };
  const [loaded] = useAsync((signal?: AbortSignal) => api.myConcepts(filter, signal), [status, grouping, q, version]);
  const [extra, setExtra] = useState<MyConceptRow[]>([]);
  useEffect(() => setExtra([]), [loaded]);
  const select = (id: string) => {
    setSelected(id);
    if (window.matchMedia(STACKED).matches) {
      requestAnimationFrame(() => document.querySelector(".kdetail")?.scrollIntoView({ block: "start" }));
    }
  };
  if (loaded.state === "loading") return <div className="skeleton" aria-busy aria-label={msg.knowledge.loadingAria} />;
  if (loaded.state === "error") return <div className="view-msg">{loaded.message}</div>;
  const page = loaded.data;
  const rows = [...page.items, ...extra];
  const more = async () => {
    try {
      const next = await api.myConcepts({ ...filter, offset: rows.length });
      setExtra((items) => [...items, ...next.items]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.knowledge.loadFailedRetry);
    }
  };
  const mine = page.counts.learning + page.counts.mastered;
  const filters: [StatusFilter, string, number][] = [
    ["all", msg.library.allLabel, mine],
    ["learning", msg.knowledge.conceptStatuses.learning, page.counts.learning],
    ["mastered", msg.knowledge.conceptStatuses.mastered, page.counts.mastered],
    ...(page.counts.dismissed > 0 || status === "dismissed" ? [["dismissed", msg.knowledge.conceptStatuses.dismissed, page.counts.dismissed] as [StatusFilter, string, number]] : []),
  ];
  const current = selected || rows[0]?.concept.concept_id || null;
  return (
    <div className="kb-block">
      <h2 className="block-title">{msg.knowledge.myConceptsTitle} <span className="block-sub">{mine}</span></h2>
      <div className="filters">
        <div className="filters-group" role="group" aria-label={msg.knowledge.filterStatusAria}>
          {filters.map(([key, label, n]) => (
            <button key={key} className="filter" aria-pressed={status === key} onClick={() => setStatus(key)}>{label}<span className="n">{n}</span></button>
          ))}
        </div>
        <div className="seg" role="group" aria-label={msg.knowledge.groupingAria}>
          {GROUPING_ORDER.map((key) => <button key={key} aria-pressed={grouping === key} onClick={() => setGrouping(key)}>{msg.knowledge.groupings[key]}</button>)}
        </div>
        <input className="field" type="search" placeholder={msg.knowledge.searchConceptsPlaceholder} aria-label={msg.knowledge.searchConceptsPlaceholder} value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      <MergeSuggestions version={version} onChanged={onChanged} />
      {rows.length === 0 ? <Empty page={page} query={q} status={status} /> : (
        <div className="kb">
          <div>
            {q.trim() && <div className="tag">{t(msg.knowledge.foundCount, { n: page.concepts })}</div>}
            <Rows rows={rows} grouping={grouping} selected={current} onSelect={select} />
            {hasMore(page, rows.length) && (
              <button className="ghost kmore" onClick={() => void more()}>{t(msg.knowledge.showMoreConcepts, { n: Math.min(PAGE_SIZE, page.total - rows.length), total: page.total })}</button>
            )}
          </div>
          {current && <ConceptDetail key={current} conceptId={current} onSelect={select} onChanged={onChanged} />}
        </div>
      )}
    </div>
  );
}
