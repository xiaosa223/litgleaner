import { ArrowUpRight, Check, ChevronDown, CircleAlert, Hourglass, LogIn, Minus } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AttachPdf } from "./AddPaper";
import { api, topicApi } from "./api";
import { useI18n } from "./i18n";
import { paperPageLink } from "./pageLink";
import {
  fulltextSegments, paperFilters, providerLabel, shownPapers, stageTrail,
  type Attention, type FulltextCount, type PaperFilter, type PaperProgress, type TrailState,
} from "./surveyPapers";
import { MissingPdf, ModelText, SpaLink, useToast } from "./ui";
import { Wait } from "./Wait";

export function AttentionCard({ items, topicId, runId }: { items: Attention[]; topicId: string; runId: string }) {
  const { ui, msg, t } = useI18n();
  const p = msg.survey.papers;
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  if (items.length === 0) return null;
  const retry = async () => {
    setBusy(true);
    try {
      const { retried } = await topicApi.retryWaiting(topicId, runId);
      toast(retried ? t(p.retryWaitingSuccess, { n: retried }) : p.retryWaitingNone);
    } catch (cause) { toast(cause instanceof Error ? cause.message : p.retryFailed); }
    finally { setBusy(false); }
  };
  const first = items[0];
  return (
    <div className="sp-attention" role="alert">
      <LogIn size={18} aria-hidden />
      <div className="sp-attention-text">
        <b>{t(p.waitingForAction, { provider: providerLabel(first.provider, ui) })}</b>
        <span>{first.message}</span>
        {items.length > 1 && <span className="tag">{t(p.waitingMultiNote, { n: items.length })}</span>}
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {first.provider === "academic_browser" && (
          <button className="ghost sm" disabled={busy} onClick={() => void api.openAcademicBrowser("focus").then((r) => toast(r.ok ? p.switchAcademicOk : p.switchAcademicFail))}>
            {p.focusAcademicBrowser}
          </button>
        )}
        {first.provider === "browser" && (
          <button className="ghost sm" disabled={busy} onClick={() => void api.focusBrowserBridge().then((r) => toast(r.ok ? p.switchBrowserOk : p.switchBrowserFail))}>
            {p.focusBrowserTab}
          </button>
        )}
        <button className="primary sm" disabled={busy} onClick={() => void retry()}>{busy ? <Wait inButton>{p.submittingBtn}</Wait> : p.retryDoneBtn}</button>
      </div>
    </div>
  );
}

export function FulltextBar({ counts, active }: { counts: FulltextCount[]; active: PaperProgress | null }) {
  const { ui, msg, t } = useI18n();
  const p = msg.survey.papers;
  const segments = fulltextSegments(counts, ui);
  if (segments.length === 0) return null;
  return (
    <div className="sp-ft" aria-label={p.fulltextAria}>
      <div className="sp-ft-bar" aria-hidden>
        {segments.map((s) => <i key={s.provider} className={s.provider === "missing" ? "missing" : ""} style={{ flexGrow: s.share }} />)}
      </div>
      <div className="sp-ft-legend">
        {segments.map((s) => <span key={s.provider} className={s.provider === "missing" ? "missing" : ""}>{s.label} <b>{s.count}</b></span>)}
        {active && <span className="sp-ft-now"><Wait noRole timer={false}>{null}</Wait>{t(p.fetchingNow, { title: active.title })}</span>}
      </div>
    </div>
  );
}

function TrailIcon({ state }: { state: TrailState }) {
  if (state === "done") return <Check size={12} aria-hidden />;
  if (state === "failed" || state === "dropped") return <CircleAlert size={12} aria-hidden />;
  if (state === "waiting") return <Hourglass size={12} aria-hidden />;
  return <Minus size={12} aria-hidden />;
}

function PaperRow({ paper, open, onToggle }: { paper: PaperProgress; open: boolean; onToggle: () => void }) {
  const { ui, msg, t } = useI18n();
  const p = msg.survey.papers;
  const trail = stageTrail(paper, ui);
  const [attached, setAttached] = useState(false);
  useEffect(() => setAttached(false), [paper]);
  const missing = paper.pdf_missing && !attached;
  return (
    <li className={`sp-row ${paper.state}${open ? " open" : ""}`} data-k={paper.paper_id}>
      <button className="sp-row-head" aria-expanded={open} onClick={onToggle}>
        <span className="sp-dot" aria-hidden />
        <span className="sp-title">{paper.title}</span>
        {missing && <MissingPdf />}
        <span className="sp-meta">
          {paper.score !== null && <b>{Math.round(paper.score)}</b>}
          <span>{trail.find((item) => item.stage === paper.stage)?.label} · {p.states[paper.state]}</span>
        </span>
        <ChevronDown size={14} aria-hidden className="sp-chev" />
      </button>
      {open && (
        <div className="sp-detail">
          <ol className="sp-trail">
            {trail.map((item) => <li key={item.stage} className={item.state}><TrailIcon state={item.state} />{item.label}</li>)}
          </ol>
          {paper.note && (paper.state === "dropped" ? <ModelText text={paper.note} /> : <p className="tag">{paper.note}</p>)}
          <div className="sp-detail-foot">
            {paper.fulltext_source && <span className="tag">{t(p.fulltextFrom, { provider: providerLabel(paper.fulltext_source, ui) })}</span>}
            {paper.score !== null && <span className="tag">{t(p.scoreOutOf100, { score: Math.round(paper.score) })}</span>}
            {paper.fulltext_source && <SpaLink href={paperPageLink(paper.paper_id, null)}>{p.openReader}<ArrowUpRight size={12} aria-hidden /></SpaLink>}
            {attached && <span className="tag">{p.pdfAttachedParsing}</span>}
            {missing && paper.state !== "dropped" && <AttachPdf paper={{ id: paper.paper_id, title: paper.title }} onAdded={() => setAttached(true)} />}
          </div>
        </div>
      )}
    </li>
  );
}

function useReorder(list: HTMLOListElement | null, keys: string): void {
  const tops = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    if (!list) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const next = new Map<string, number>();
    for (const row of list.querySelectorAll<HTMLElement>(":scope > li")) {
      const key = row.dataset.k!;
      const top = row.offsetTop;
      next.set(key, top);
      const before = tops.current.get(key);
      if (!still && before !== undefined && before !== top) {
        row.animate([{ transform: `translateY(${before - top}px)` }, { transform: "none" }], { duration: 320, easing: "cubic-bezier(.22, 1, .36, 1)" });
      }
    }
    tops.current = next;
  }, [list, keys]);
}

export function PaperFlow({ papers, filter, onFilter }: { papers: PaperProgress[]; filter: PaperFilter; onFilter: (filter: PaperFilter) => void }) {
  const { ui, msg } = useI18n();
  const p = msg.survey.papers;
  const [open, setOpen] = useState<string | null>(null);
  const [list, setList] = useState<HTMLOListElement | null>(null);
  const shown = shownPapers(papers, filter);
  useReorder(list, shown.map((item) => `${item.paper_id}:${item.state}`).join("|"));
  if (papers.length === 0) return null;
  return (
    <div className="sp-flow">
      <div className="sp-filters" role="group" aria-label={p.filterGroupAria}>
        {paperFilters(papers, ui).map((f) => (
          <button key={f.key} aria-pressed={filter === f.key} onClick={() => onFilter(f.key)}>{f.label}<span>{f.count}</span></button>
        ))}
      </div>
      <ol className="sp-list" ref={setList}>
        {shown.map((paper) => (
          <PaperRow key={paper.paper_id} paper={paper} open={open === paper.paper_id}
            onToggle={() => setOpen(open === paper.paper_id ? null : paper.paper_id)} />
        ))}
      </ol>
      {shown.length === 0 && <p className="tag">{p.noPapersInFilter}</p>}
    </div>
  );
}
