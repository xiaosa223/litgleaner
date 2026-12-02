import { useEffect, useMemo, useRef, useState } from "react";
import { topicApi } from "../api";
import { useI18n } from "../i18n";
import { paths } from "../router";
import { normalizeWeights, totalWeight, validateRubricDraft, type RankingPreview as RankingResult, type RubricUpdateBody } from "../rubricForm";
import { SpaLink } from "../ui";
import { Wait } from "../Wait";

const TOP = 5;
type Row = RankingResult["rows"][number];

function movement(
  row: Row,
  r: ReturnType<typeof useI18n>["msg"]["topicRubric"],
  t: ReturnType<typeof useI18n>["t"],
): string {
  if (row.before_rank > TOP && row.after_rank <= TOP) return t(r.moveTopEnter, { top: TOP });
  if (row.before_rank <= TOP && row.after_rank > TOP) return t(r.moveTopExit, { top: TOP });
  const delta = row.before_rank - row.after_rank;
  return delta > 0 ? t(r.moveUp, { delta }) : delta < 0 ? t(r.moveDown, { delta: -delta }) : r.moveUnchanged;
}

export function RankingPreview({ topicId, draft }: { topicId: string; draft: RubricUpdateBody }) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRubric;
  const previewFailedRef = useRef(r.previewFailed);
  previewFailedRef.current = r.previewFailed;
  const [result, setResult] = useState<RankingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const previewDraft = useMemo(() => totalWeight(draft) !== 100 ? normalizeWeights(draft) : draft, [draft]);
  const invalid = validateRubricDraft(previewDraft, ui);
  useEffect(() => {
    setResult(null);
    setError(null);
    if (invalid) return;
    let active = true;
    const timer = window.setTimeout(() => {
      topicApi.previewRubric(topicId, previewDraft).then(
        data => { if (active) setResult(data); },
        cause => { if (active) setError(cause instanceof Error ? cause.message : previewFailedRef.current); },
      );
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [topicId, previewDraft, invalid, retry]);
  const tier = (key: string) => draft.tiers.find(item => item.key === key)?.label ?? (key === draft.provisional.tier ? r.provisionalTierFallback : key);
  const counts = result?.tier_counts.filter(item => item.before + item.after > 0) ?? [];
  return (
    <section className="rubric-preview panel-card" aria-label={r.previewAria} aria-live="polite">
      <h2 className="block-title">{r.previewTitle}</h2>
      {invalid && <p className="tag">{invalid}</p>}
      {!invalid && error && <p role="alert">{error} <button className="ghost sm" onClick={() => setRetry(retry + 1)}>{msg.common.retry}</button></p>}
      {!invalid && !error && !result && <Wait>{r.recalcWait}</Wait>}
      {!invalid && result?.state === "reassessment_required" && <p>{r.reassessRequiredNote}</p>}
      {!invalid && result?.state === "ready" && <>
        {result.comparable === 0 && <p>{r.comparableEmptyNote}</p>}
        {counts.length > 0 && (
          <ul className="rubric-tier-counts">
            {counts.map(item => (
              <li key={item.tier} className={item.before !== item.after ? "changed" : undefined}>
                <span>{tier(item.tier)}</span>
                <b>{item.before === item.after ? item.after : `${item.before} → ${item.after}`}</b>
                <small>{r.papersUnit}</small>
              </li>
            ))}
          </ul>
        )}
        {result.comparable > 0 && (
          <p className="tag">
            {t(r.comparableSummary, {
              total: result.comparable,
              tail: result.changed_total > 0 ? t(r.comparableChangedTail, { top: TOP, changed: result.changed_total }) : r.comparableUnchangedTail,
              limitNote: result.rows.length < result.changed_total ? t(r.comparableLimitNote, { shown: result.rows.length }) : "",
            })}
          </p>
        )}
        {result.missing > 0 && <p className="tag">{t(r.missingComparableNote, { n: result.missing })}</p>}
        <ol className="rubric-preview-rows">
          {result.rows.map(row => {
            const move = movement(row, r, t);
            return (
              <li key={row.paper_id} data-move={move}>
                <SpaLink className="link" href={paths.paper(row.paper_id)}>{row.title}</SpaLink>
                <div><b>{move}</b> · {t(r.rankMoveLine, { beforeRank: row.before_rank, afterRank: row.after_rank, beforeScore: row.before_score, afterScore: row.after_score })}</div>
                {row.before_tier !== row.after_tier && <div className="tag">{t(r.tierMoveLine, { before: tier(row.before_tier), after: tier(row.after_tier) })}</div>}
                {Object.keys(row.changed_levels).length > 0 && (
                  <div className="tag">
                    {t(r.changedLevelsLine, {
                      items: Object.entries(row.changed_levels)
                        .map(([label, level]) => t(r.changedLevelItem, { label, level, max: draft.levels_max }))
                        .join(" · "),
                    })}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </>}
    </section>
  );
}
