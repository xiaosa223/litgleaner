import { publicationBadges } from "./publication";
import type { InboxItem } from "./types";

type Publication = Pick<InboxItem, "venue" | "published_at" | "publication">;

export function publicationByline({ venue, published_at, publication }: Publication): string {
  return [venue || publication?.name || publication?.open?.display_name, published_at?.slice(0, 4)].filter(Boolean).join(" · ");
}

export function PublicationBadges({ paper }: { paper: Publication }) {
  const badges = publicationBadges(paper.publication);
  if (badges.length === 0) return null;
  return <span className="pub-badges">{badges.map(text => <span key={text} className="pub-badge">{text}</span>)}</span>;
}

function OpenMetrics({ open }: { open: NonNullable<NonNullable<Publication["publication"]>["open"]> }) {
  const facts = [
    open.publisher && `出版者 ${open.publisher}`,
    open.h_index !== null && `h 指数 ${open.h_index}`,
    open.two_year_mean_citedness !== null && `两年篇均被引 ${open.two_year_mean_citedness.toFixed(2)}`,
    open.is_in_doaj && "DOAJ 收录",
    open.is_core && "OpenAlex 核心期刊",
  ].filter(Boolean);
  if (facts.length === 0) return null;
  return (
    <div>
      <b>开放指标</b>{facts.map(text => <span key={String(text)}> · {text}</span>)}
      <div className="tag">来源 · {open.source}，{open.fetched_at.slice(0, 10)} 同步；篇均被引不是 JCR 影响因子</div>
    </div>
  );
}

export function PublicationDetails({ paper, inHeader = false }: { paper: Publication; inHeader?: boolean }) {
  const info = paper.publication;
  const hasDetails = info && (info.publisher || info.issn || info.metrics?.length || info.tier || info.impact_factor != null || info.open);
  if (!hasDetails && (!inHeader || !publicationByline(paper))) return null;
  return (
    <details className={`publication-details${inHeader ? " publication-header" : ""}`}>
      <summary>出版信息</summary>
      <div className="publication-facts">
        {inHeader && <b>{publicationByline(paper)}</b>}
        {info && <>
          {info.publisher && <div>出版者 · {info.publisher}</div>}
          {info.issn && <div>ISSN · {info.issn}</div>}
          {info.metrics?.map(metric => (
            <div key={JSON.stringify([metric.system, metric.year, metric.subject, metric.source])}>
              <b>{metric.system} {metric.year}</b>
              {[metric.subject, metric.tier, metric.impact_factor === null ? null : `影响因子 ${metric.impact_factor}`]
                .filter(Boolean).map(text => <span key={text}> · {text}</span>)}
              <div className="tag">来源 · {metric.source}</div>
            </div>
          ))}
          {info.open && <OpenMetrics open={info.open} />}
          {(info.tier || info.impact_factor !== null) && <div className="tag">
            {[info.tier, info.impact_factor === null ? null : `影响因子 ${info.impact_factor}`].filter(Boolean).join(" · ")}（历史记录，未注明年份或来源）
          </div>}
        </>}
      </div>
    </details>
  );
}
