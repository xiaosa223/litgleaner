import { useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import { Modal, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";
import { VenueSync } from "./VenueSync";

export function VenueSettings() {
  const toast = useToast();
  const { msg, t } = useI18n();
  const v = msg.settings.venues;
  const [state, reload] = useAsync(() => api.venues(), []);
  const [open, setOpen] = useState(false);
  const [csv, setCsv] = useState("");
  const [mode, setMode] = useState<"merge" | "replace">("merge");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (state.state === "error") return null;

  const onFile = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setCsv(await file.text());
    setError(null);
  };

  const submit = async () => {
    if (!csv.trim()) {
      setError(v.emptyCsvError);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.importVenues(csv, mode);
      const rescored = res.rescored > 0 ? t(v.importRescoredSuffix, { n: res.rescored }) : "";
      toast(t(v.importSuccessToast, { imported: res.imported, total: res.total, rescored }));
      setOpen(false);
      setCsv("");
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : v.importFailed);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h2 className="block-title">{v.sectionTitle}</h2>
      <div className="group">
        {state.state === "loading" && (
          <div className="setting">
            <span><Wait>{v.loading}</Wait></span>
          </div>
        )}
        {state.state === "ready" && (
          <div className="setting" id="venues">
            <div>
              <b>{v.title}</b>
              <span className="d">
                {v.descBase}
                {state.data.total > 0
                  ? t(v.descHasEntries, {
                      total: state.data.total,
                      names: state.data.entries.slice(0, 3).map((e) => e.name ?? e.issn).filter(Boolean).join(v.listSeparator),
                    })
                  : v.descEmpty}
              </span>
            </div>
            <button className={state.data.total > 0 ? "ghost sm" : "primary sm"} onClick={() => setOpen(true)}>
              {state.data.total > 0 ? v.importUpdateBtn : v.importCsvBtn}
            </button>
          </div>
        )}
        <VenueSync />
      </div>

      {open && (
        <Modal title={v.modalTitle} onClose={() => setOpen(false)} width={600}>
          <p className="tag" style={{ marginTop: 0 }}>
            {v.formatLead} {v.formatMatchPrefix}<code>name</code>{v.formatMatchMid}<code>issn</code>{v.formatMatchMid2}<code>publisher</code>{v.formatMatchMid3}<code>indexes</code>{v.formatMatchSuffix}
          </p>
          <div className="row" style={{ gap: 8, marginBottom: 8, flexWrap: "wrap" }}>
            <label className="ghost sm" style={{ cursor: "pointer" }}>
              {v.pickFileBtn}
              <input type="file" accept=".csv,.tsv,.txt" hidden onChange={(e) => { void onFile(e.target.files); e.target.value = ""; }} />
            </label>
            <button className="ghost sm" type="button" onClick={() => { setCsv(v.sampleCsv); setError(null); }}>
              {v.fillSampleBtn}
            </button>
            <label className="tag" style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center" }}>
              <input type="checkbox" checked={mode === "replace"} onChange={(e) => setMode(e.target.checked ? "replace" : "merge")} />
              {v.replaceModeLabel}
            </label>
          </div>
          <div className="form-row">
            <label htmlFor="venue-csv">{v.textareaLabel}</label>
            <textarea
              id="venue-csv"
              className="field"
              rows={8}
              value={csv}
              onChange={(e) => { setCsv(e.target.value); setError(null); }}
              placeholder={v.sampleCsv}
              style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontSize: 12 }}
            />
          </div>
          {state.state === "ready" && state.data.entries.length > 0 && (
            <div className="tag" style={{ marginBottom: 6 }}>
              {v.previewPrefix}{state.data.entries.slice(0, 6).map((item, idx) => (
                <span key={idx} style={{ marginRight: 10 }}>
                  {item.name ?? item.issn}
                  {item.tier ? ` [${item.tier}]` : ""}
                  {item.impact_factor !== null ? ` IF=${item.impact_factor}` : ""}
                </span>
              ))}
            </div>
          )}
          <div className={`hint-line${error ? " bad" : ""}`} role="alert">{error}</div>
          <div className="dialog-actions">
            <button className="ghost" onClick={() => setOpen(false)}>{msg.common.cancel}</button>
            <button className="primary" disabled={busy} onClick={() => void submit()}>
              {busy ? <Wait inButton>{v.importingBtn}</Wait> : v.saveRescoreBtn}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
