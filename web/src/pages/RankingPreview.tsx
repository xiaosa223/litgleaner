import { useEffect, useMemo, useState } from "react";
import { topicApi } from "../api";
import { paths } from "../router";
import { normalizeWeights, totalWeight, validateRubricDraft, type RankingPreview as RankingResult, type RubricUpdateBody } from "../rubricForm";
import { SpaLink } from "../ui";
import { Wait } from "../Wait";

const TOP = 5;
type Row = RankingResult["rows"][number];

function movement(row: Row): string {
  if (row.before_rank > TOP && row.after_rank <= TOP) return "新进前 5";
  if (row.before_rank <= TOP && row.after_rank > TOP) return "挤出前 5";
  const delta = row.before_rank - row.after_rank;
  return delta > 0 ? `上升 ${delta} 名` : delta < 0 ? `下降 ${-delta} 名` : "名次不变";
}

export function RankingPreview({ topicId, draft }: { topicId: string; draft: RubricUpdateBody }) {
  const [result, setResult] = useState<RankingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const previewDraft = useMemo(() => totalWeight(draft) !== 100 ? normalizeWeights(draft) : draft, [draft]);
  const invalid = validateRubricDraft(previewDraft);
  useEffect(() => {
    setResult(null);
    setError(null);
    if (invalid) return;
    let active = true;
    const timer = window.setTimeout(() => {
      topicApi.previewRubric(topicId, previewDraft).then(
        data => { if (active) setResult(data); },
        cause => { if (active) setError(cause instanceof Error ? cause.message : "排名预览失败"); },
      );
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [topicId, previewDraft, invalid, retry]);
  const tier = (key: string) => draft.tiers.find(item => item.key === key)?.label ?? (key === draft.provisional.tier ? "需要全文" : key);
  const counts = result?.tier_counts.filter(item => item.before + item.after > 0) ?? [];
  return (
    <section className="rubric-preview panel-card" aria-label="排名预览" aria-live="polite">
      <h2 className="block-title">改动的影响</h2>
      {invalid && <p className="tag">{invalid}</p>}
      {!invalid && error && <p role="alert">{error} <button className="ghost sm" onClick={() => setRetry(retry + 1)}>重试</button></p>}
      {!invalid && !error && !result && <Wait>正在试算…</Wait>}
      {!invalid && result?.state === "reassessment_required" && <p>评分问题或维度已更改。旧论文需要重评才能比较名次。</p>}
      {!invalid && result?.state === "ready" && <>
        {result.comparable === 0 && <p>本课题暂无可比的维度评估。</p>}
        {counts.length > 0 && (
          <ul className="rubric-tier-counts">
            {counts.map(item => (
              <li key={item.tier} className={item.before !== item.after ? "changed" : undefined}>
                <span>{tier(item.tier)}</span>
                <b>{item.before === item.after ? item.after : `${item.before} → ${item.after}`}</b>
                <small>篇</small>
              </li>
            ))}
          </ul>
        )}
        {result.comparable > 0 && <p className="tag">
          共 {result.comparable} 篇可比，{result.changed_total > 0 ? `下面是前 ${TOP} 名和名次或等级有变化的 ${result.changed_total} 篇` : "名次和等级都没有变化"}
          {result.rows.length < result.changed_total && `（只列前 ${result.rows.length} 篇）`}
        </p>}
        {result.missing > 0 && <p className="tag">{result.missing} 篇缺少可比评估，需要重评。</p>}
        <ol className="rubric-preview-rows">
          {result.rows.map(row => (
            <li key={row.paper_id} data-move={movement(row)}>
              <SpaLink className="link" href={paths.paper(row.paper_id)}>{row.title}</SpaLink>
              <div><b>{movement(row)}</b> · 第 {row.before_rank} → {row.after_rank} 名 · {row.before_score} → {row.after_score} 分</div>
              {row.before_tier !== row.after_tier && <div className="tag">等级 {tier(row.before_tier)} → {tier(row.after_tier)}</div>}
              {Object.keys(row.changed_levels).length > 0 &&
                <div className="tag">改权重的分项等级 {Object.entries(row.changed_levels).map(([label, level]) => `${label} ${level}/${draft.levels_max}`).join(" · ")}</div>}
            </li>
          ))}
        </ol>
      </>}
    </section>
  );
}
