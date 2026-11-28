import { useState } from "react";
import { topicApi, type TopicAuditView } from "../api";
import { paths } from "../router";
import { SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

export function TopicAuditTab({ topicId }: { topicId: string }) {
  const toast = useToast();
  const [state, reload] = useAsync(() => topicApi.audit(topicId), [topicId]);
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);

  if (state.state === "loading") return <div className="view-msg"><Wait>正在汇总覆盖度与误杀抽查…</Wait></div>;
  if (state.state === "error") return <div className="view-msg">{state.message}</div>;
  const audit: TopicAuditView = state.data;
  const c = audit.coverage;

  const diagnose = async () => {
    const trimmed = identifier.trim();
    if (!trimmed) return;
    setBusy(true);
    try {
      const res = await topicApi.diagnoseMiss(topicId, trimmed);
      toast(`诊断完成：${res.reason}`);
      setIdentifier("");
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : "排查失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h2 className="block-title">覆盖率汇总</h2>
      <div className="pcard">
        <div className="audit-grid">
          <div><span className="tag">调研入库</span><b>{c.surveyed}</b></div>
          <div><span className="tag">进入候选</span><b>{c.discovered}</b></div>
          <div><span className="tag">初筛通过</span><b>{c.triaged_in}</b></div>
          <div><span className="tag">正文提炼</span><b>{c.extracted}</b></div>
          <div><span className="tag">完成评分</span><b>{c.assessed}</b></div>
          <div><span className="tag">最终推荐</span><b>{c.recommended}</b></div>
          <div><span className="tag">种子召回</span><b>{c.seed_hits} / {c.seed_total}</b></div>
        </div>
        {c.missed_seeds.length > 0 && (
          <p className="hint-line bad" style={{ marginTop: 10 }}>
            未命中的种子论文：{c.missed_seeds.join("、")}
          </p>
        )}
      </div>

      <h2 className="block-title">误杀抽查（门槛维度无法判断导致落选）</h2>
      {audit.gate_drops.length === 0 ? (
        <div className="pcard"><span className="tag">当前没有因“门槛维度无法判断”被淘汰的候选论文。</span></div>
      ) : (
        <div className="work-list">
          {audit.gate_drops.map((item) => (
            <div className="pcard" key={item.paper_id}>
              <div className="pcard-top">
                <SpaLink className="link" href={paths.paper(item.paper_id)}>{item.title}</SpaLink>
                {item.score !== null && <span className="tag">分 {item.score}</span>}
              </div>
              <div className="tag" style={{ marginTop: 4 }}>无法判断：{item.undetermined.join("、")}</div>
            </div>
          ))}
        </div>
      )}

      <h2 className="block-title">漏检论文排查与记录</h2>
      <div className="pcard">
        <div className="row" style={{ gap: 8 }}>
          <input className="field" style={{ flex: 1 }} value={identifier} placeholder="输入漏检论文的 DOI、arXiv 编号或标题关键字…"
            onChange={(e) => setIdentifier(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void diagnose(); } }} />
          <button type="button" className="primary sm" disabled={busy || !identifier.trim()} onClick={() => void diagnose()}>
            {busy ? <Wait inButton>排查中…</Wait> : "排查原因"}
          </button>
        </div>
        {audit.miss_logs.length > 0 && (
          <ul className="list" style={{ marginTop: 12 }}>
            {audit.miss_logs.map((entry) => (
              <li key={entry.id}>
                <b>{entry.identifier}</b> · <span className="badge b-state">{entry.reason}</span>
                <div className="tag">{entry.detail}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
