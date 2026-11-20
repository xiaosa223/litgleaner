import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { INSTITUTIONAL_POLL_MS, institutionalAction, institutionalHint, offersInstitutional, type InstitutionalPdf } from "./institutionalPdf";
import { Wait } from "./Wait";

export function InstitutionalFulltext({ paperId, onAdded }: { paperId: string; onAdded: () => void }) {
  const [view, setView] = useState<InstitutionalPdf | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requested = useRef(false);
  useEffect(() => {
    let alive = true;
    api.institutionalPdf(paperId).then((next) => {
      if (!alive) return;
      requested.current = next.status === "pending";
      setView(next);
    }, () => { if (alive) setView(null); });
    return () => { alive = false; };
  }, [paperId]);
  useEffect(() => {
    if (view?.status === "ready" && requested.current) onAdded();
    if (view?.status !== "pending") return;
    const timer = window.setTimeout(() => {
      api.institutionalPdf(paperId).then(setView, () => setError("暂时查不到下载进度，请稍后刷新论文查看。"));
    }, INSTITUTIONAL_POLL_MS);
    return () => window.clearTimeout(timer);
  }, [view, paperId, onAdded]);
  if (!offersInstitutional(view)) return null;
  const pending = view.status === "pending";
  const start = () => {
    requested.current = true;
    setError(null);
    api.requestInstitutionalPdf(paperId).then(setView, (problem: unknown) => {
      setError(problem instanceof Error ? problem.message : "无法发起学校订阅下载");
    });
  };
  return (
    <div className="form-row">
      <button type="button" className="ghost sm" disabled={pending} onClick={start}>
        {pending ? <Wait inButton>InstSci 正在下载…</Wait> : institutionalAction(view.status)}
      </button>
      <span className="tag" role="status">{error ?? institutionalHint(view)}</span>
    </div>
  );
}
