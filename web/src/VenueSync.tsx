import { useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import { useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

export function VenueSync() {
  const toast = useToast();
  const { msg, t } = useI18n();
  const v = msg.settings.venues;
  const [state, reload] = useAsync(() => api.venueSync(), []);
  const [busy, setBusy] = useState(false);
  if (state.state !== "ready") return null;
  const status = state.data;
  const sync = async () => {
    setBusy(true);
    try {
      const run = await api.syncVenues();
      toast(run.failed.length > 0
        ? t(v.syncSuccessPartial, { updated: run.updated, failed: run.failed.length })
        : t(v.syncSuccessAll, { updated: run.updated }));
      reload();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : v.syncFailed);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="setting">
      <div>
        <b>{v.syncTitle}</b>
        <span className="d">
          {status.enabled
            ? t(v.syncEnabledDesc, {
                source: status.source ?? v.syncDefaultSource,
                venues: status.venues,
                lastSynced: status.last_synced_at ? t(v.syncLastSyncedSuffix, { date: status.last_synced_at.slice(0, 10) }) : "",
              })
            : v.syncDisabledDesc}
        </span>
      </div>
      {status.enabled && (
        <button className="ghost sm" disabled={busy || status.running} onClick={() => void sync()}>
          {busy || status.running ? <Wait inButton>{v.syncingBtn}</Wait> : v.syncNowBtn}
        </button>
      )}
    </div>
  );
}
