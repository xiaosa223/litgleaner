import { useState } from "react";
import { api } from "./api";
import { useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

export function VenueSync() {
  const toast = useToast();
  const [state, reload] = useAsync(() => api.venueSync(), []);
  const [busy, setBusy] = useState(false);
  if (state.state !== "ready") return null;
  const status = state.data;
  const sync = async () => {
    setBusy(true);
    try {
      const run = await api.syncVenues();
      toast(run.failed.length > 0 ? `已更新 ${run.updated} 本，${run.failed.length} 本没有取到` : `已更新 ${run.updated} 本期刊的开放指标`);
      reload();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "同步失败");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="setting">
      <div>
        <b>开放期刊指标</b>
        <span className="d">
          {status.enabled
            ? `从 ${status.source ?? "开放数据"} 自动同步文库和推荐里出现的期刊：出版者、DOAJ 收录、h 指数、两年篇均被引，每 30 天刷新。已有 ${status.venues} 本${status.last_synced_at ? `，最近一次 ${status.last_synced_at.slice(0, 10)}` : ""}。不含中科院分区和 JCR 影响因子，这两项请在上面导入。`
            : "没有启用开放期刊指标来源。"}
        </span>
      </div>
      {status.enabled && (
        <button className="ghost sm" disabled={busy || status.running} onClick={() => void sync()}>
          {busy || status.running ? <Wait inButton>正在同步…</Wait> : "立即同步"}
        </button>
      )}
    </div>
  );
}
