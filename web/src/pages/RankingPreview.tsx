import { useEffect, useMemo, useState } from "react";
import { topicApi } from "../api";
import { paths } from "../router";
import { normalizeWeights, totalWeight, validateRubricDraft, type RankingPreview as RankingResult, type RubricUpdateBody } from "../rubricForm";
import { SpaLink } from "../ui";
import { Wait } from "../Wait";

export function RankingPreview({ topicId, draft, onNormalize }: {
  topicId: string; draft: RubricUpdateBody; onNormalize: () => void;
}) {
  const [result, setResult] = useState<RankingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const normalized = totalWeight(draft) !== 100;
  const previewDraft = useMemo(() => normalized ? normalizeWeights(draft) : draft, [draft, normalized]);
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
  const tier = (key: string) => draft.tiers.find(item => item.key === key)?.label ?? key;
  return (
    <section className="rubric-preview panel-card" aria-label="排名预览" aria-live="polite">
      <h2 className="block-title">排名预览</h2>
      {invalid && <p className="tag">{invalid}</p>}
      {normalized && <div className="rubric-preview-normalize">
        <p className="tag">试算按比例折算为 100%。</p>
        <button className="ghost sm" onClick={onNormalize}>应用折算权重</button>
      </div>}
      {!invalid && error && <p role="alert">{error} <button className="ghost sm" onClick={() => setRetry(retry + 1)}>重试</button></p>}
      {!invalid && !error && !result && <Wait>正在试算…</Wait>}
      {!invalid && result?.state === "reassessment_required" && <p>评分问题或维度已更改。旧论文需要重评才能比较名次。</p>}
      {!invalid && result?.state === "ready" && <>
        {result.comparable === 0 && <p>本课题暂无可比的维度评估。</p>}
        {result.comparable > 0 && <p className="tag">草稿排名前 {result.rows.length} 篇，共 {result.comparable} 篇可比</p>}
        {result.missing > 0 && <p className="tag">{result.missing} 篇缺少可比评估，需要重评。</p>}
        <ol className="rubric-preview-rows">
          {result.rows.map(row => (
            <li key={row.paper_id}>
              <SpaLink className="link" href={paths.paper(row.paper_id)}>{row.title}</SpaLink>
              <div>第 {row.before_rank} 名 → 第 {row.after_rank} 名 · {row.before_score} → {row.after_score} 分</div>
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
