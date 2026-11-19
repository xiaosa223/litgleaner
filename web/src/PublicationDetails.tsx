import type { InboxItem } from "./types";

type Publication = Pick<InboxItem, "venue" | "published_at" | "publication">;

export function publicationByline({ venue, published_at, publication }: Publication): string {
  return [venue || publication?.name, published_at?.slice(0, 4), publication?.indexes?.join(" / ")].filter(Boolean).join(" · ");
}

export function PublicationDetails({ paper, inHeader = false }: { paper: Publication; inHeader?: boolean }) {
  const info = paper.publication;
  const hasDetails = info && (info.publisher || info.issn || info.metrics?.length || info.tier || info.impact_factor != null);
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
          {(info.tier || info.impact_factor !== null) && <div className="tag">
            {[info.tier, info.impact_factor === null ? null : `影响因子 ${info.impact_factor}`].filter(Boolean).join(" · ")}（历史记录，未注明年份或来源）
          </div>}
        </>}
      </div>
    </details>
  );
}
