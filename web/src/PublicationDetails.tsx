import { useI18n } from "./i18n";
import { publicationBadges } from "./publication";
import type { InboxItem } from "./types";

type Publication = Pick<InboxItem, "venue" | "published_at" | "publication">;

export function publicationByline({ venue, published_at, publication }: Publication): string {
  return [venue || publication?.name || publication?.open?.display_name, published_at?.slice(0, 4)].filter(Boolean).join(" · ");
}

export function PublicationBadges({ paper }: { paper: Publication }) {
  const { ui } = useI18n();
  const badges = publicationBadges(paper.publication, ui);
  if (badges.length === 0) return null;
  return <span className="pub-badges">{badges.map(text => <span key={text} className="pub-badge">{text}</span>)}</span>;
}

function OpenMetrics({ open }: { open: NonNullable<NonNullable<Publication["publication"]>["open"]> }) {
  const { msg, t } = useI18n();
  const facts = [
    open.publisher && t(msg.publication.publisherPrefix, { name: open.publisher }),
    open.h_index !== null && t(msg.publication.hIndex, { n: open.h_index }),
    open.two_year_mean_citedness !== null && t(msg.publication.twoYearCitedness, { val: open.two_year_mean_citedness.toFixed(2) }),
    open.is_in_doaj && msg.publication.inDoaj,
    open.is_core && msg.publication.openAlexCore,
  ].filter(Boolean);
  if (facts.length === 0) return null;
  return (
    <div>
      <b>{msg.publication.openMetricsHeading}</b>{facts.map(text => <span key={String(text)}> · {text}</span>)}
      <div className="tag">{t(msg.publication.openMetricsFootnote, { source: open.source, date: open.fetched_at.slice(0, 10) })}</div>
    </div>
  );
}

export function PublicationDetails({ paper, inHeader = false }: { paper: Publication; inHeader?: boolean }) {
  const { msg, t } = useI18n();
  const info = paper.publication;
  const hasDetails = info && (info.publisher || info.issn || info.metrics?.length || info.tier || info.impact_factor != null || info.open);
  if (!hasDetails && (!inHeader || !publicationByline(paper))) return null;
  return (
    <details className={`publication-details${inHeader ? " publication-header" : ""}`}>
      <summary>{msg.publication.detailsSummary}</summary>
      <div className="publication-facts">
        {inHeader && <b>{publicationByline(paper)}</b>}
        {info && <>
          {info.publisher && <div>{t(msg.publication.publisherRow, { name: info.publisher })}</div>}
          {info.issn && <div>{t(msg.publication.issnRow, { issn: info.issn })}</div>}
          {info.metrics?.map(metric => (
            <div key={JSON.stringify([metric.system, metric.year, metric.subject, metric.source])}>
              <b>{metric.system} {metric.year}</b>
              {[metric.subject, metric.tier, metric.impact_factor === null ? null : t(msg.publication.impactFactor, { factor: metric.impact_factor })]
                .filter(Boolean).map(text => <span key={text}> · {text}</span>)}
              <div className="tag">{t(msg.publication.sourceRow, { source: metric.source })}</div>
            </div>
          ))}
          {info.open && <OpenMetrics open={info.open} />}
          {(info.tier || info.impact_factor !== null) && <div className="tag">
            {[info.tier, info.impact_factor === null ? null : t(msg.publication.impactFactor, { factor: info.impact_factor })].filter(Boolean).join(" · ")}{msg.publication.legacyTagSuffix}
          </div>}
        </>}
      </div>
    </details>
  );
}
