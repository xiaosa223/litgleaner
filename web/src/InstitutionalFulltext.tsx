import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import { INSTITUTIONAL_POLL_MS, institutionalAction, institutionalHint, offersInstitutional, type InstitutionalPdf } from "./institutionalPdf";
import { Wait } from "./Wait";

export function InstitutionalFulltext({ paperId, onAdded }: { paperId: string; onAdded: () => void }) {
  const { ui, msg } = useI18n();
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
      api.institutionalPdf(paperId).then(setView, () => setError(msg.institutionalPdf.pollError));
    }, INSTITUTIONAL_POLL_MS);
    return () => window.clearTimeout(timer);
  }, [view, paperId, onAdded, msg.institutionalPdf.pollError]);
  if (!offersInstitutional(view)) return null;
  const pending = view.status === "pending";
  const start = () => {
    requested.current = true;
    setError(null);
    api.requestInstitutionalPdf(paperId).then(setView, (problem: unknown) => {
      setError(problem instanceof Error ? problem.message : msg.institutionalPdf.requestFailed);
    });
  };
  return (
    <div className="form-row">
      <button type="button" className="ghost sm" disabled={pending} onClick={start}>
        {pending ? <Wait inButton>{msg.institutionalPdf.downloading}</Wait> : institutionalAction(view.status, ui)}
      </button>
      <span className="tag" role="status">{error ?? institutionalHint(view, ui)}</span>
    </div>
  );
}
