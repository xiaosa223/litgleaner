import { useState } from "react";
import { topicApi, type TopicAuditView } from "../api";
import { useI18n } from "../i18n";
import { paths } from "../router";
import { SpaLink, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

export function TopicAuditTab({ topicId }: { topicId: string }) {
  const { msg, t } = useI18n();
  const a = msg.topicAudit;
  const toast = useToast();
  const [state, reload] = useAsync(() => topicApi.audit(topicId), [topicId]);
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);

  if (state.state === "loading") return <div className="view-msg"><Wait>{a.loading}</Wait></div>;
  if (state.state === "error") return <div className="view-msg">{state.message}</div>;
  const audit: TopicAuditView = state.data;
  const c = audit.coverage;

  const diagnose = async () => {
    const trimmed = identifier.trim();
    if (!trimmed) return;
    setBusy(true);
    try {
      const res = await topicApi.diagnoseMiss(topicId, trimmed);
      toast(t(a.diagnoseSuccess, { reason: res.reason }));
      setIdentifier("");
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : a.diagnoseFailed);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h2 className="block-title">{a.coverageTitle}</h2>
      <div className="pcard">
        <div className="audit-grid">
          <div><span className="tag">{a.surveyed}</span><b>{c.surveyed}</b></div>
          <div><span className="tag">{a.discovered}</span><b>{c.discovered}</b></div>
          <div><span className="tag">{a.triagedIn}</span><b>{c.triaged_in}</b></div>
          <div><span className="tag">{a.extracted}</span><b>{c.extracted}</b></div>
          <div><span className="tag">{a.assessed}</span><b>{c.assessed}</b></div>
          <div><span className="tag">{a.recommended}</span><b>{c.recommended}</b></div>
          <div><span className="tag">{a.seedHits}</span><b>{c.seed_hits} / {c.seed_total}</b></div>
        </div>
        {c.missed_seeds.length > 0 && (
          <p className="hint-line bad" style={{ marginTop: 10 }}>
            {t(a.missedSeeds, { seeds: c.missed_seeds.join(a.missedJoiner) })}
          </p>
        )}
      </div>

      <h2 className="block-title">{a.gateDropsTitle}</h2>
      {audit.gate_drops.length === 0 ? (
        <div className="pcard"><span className="tag">{a.noGateDrops}</span></div>
      ) : (
        <div className="work-list">
          {audit.gate_drops.map((item) => (
            <div className="pcard" key={item.paper_id}>
              <div className="pcard-top">
                <SpaLink className="link" href={paths.paper(item.paper_id)}>{item.title}</SpaLink>
                {item.score !== null && <span className="tag">{t(a.scorePrefix, { score: item.score })}</span>}
              </div>
              <div className="tag" style={{ marginTop: 4 }}>{t(a.undeterminedPrefix, { items: item.undetermined.join(a.missedJoiner) })}</div>
            </div>
          ))}
        </div>
      )}

      <h2 className="block-title">{a.missDiagnoseTitle}</h2>
      <div className="pcard">
        <div className="row" style={{ gap: 8 }}>
          <input className="field" style={{ flex: 1 }} value={identifier} placeholder={a.missPlaceholder}
            onChange={(e) => setIdentifier(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void diagnose(); } }} />
          <button type="button" className="primary sm" disabled={busy || !identifier.trim()} onClick={() => void diagnose()}>
            {busy ? <Wait inButton>{a.diagnosingBtn}</Wait> : a.diagnoseBtn}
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
