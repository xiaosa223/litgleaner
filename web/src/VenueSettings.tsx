import { useState } from "react";
import { api } from "./api";
import { Modal, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";
import { VenueSync } from "./VenueSync";

const SAMPLE_CSV = `name,issn,publisher,indexes,system,year,subject,source,tier,impact_factor,aliases
示例期刊,,示例出版者,示例索引,示例体系,2025,示例学科,示例来源,Q1,5.0,
示例期刊,,,,示例体系,2024,示例学科,示例来源,Q2,3.5,`;

export function VenueSettings() {
  const toast = useToast();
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
      setError("请粘贴或选择包含期刊/会议信息的 CSV 或 TSV 文本。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.importVenues(csv, mode);
      toast(`已导入 ${res.imported} 条（共 ${res.total} 条）${res.rescored > 0 ? `，重算 ${res.rescored} 条评分` : ""}`);
      setOpen(false);
      setCsv("");
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "导入失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h2 className="block-title">期刊分级与影响因子</h2>
      <div className="group">
        {state.state === "loading" && (
          <div className="setting">
            <span><Wait>正在读取期刊分级表…</Wait></span>
          </div>
        )}
        {state.state === "ready" && (
          <div className="setting" id="venues">
            <div>
              <b>自定义分区与影响因子清单</b>
              <span className="d">
                供课题“评分准则”中的期刊/会议影响力打分和分区门槛使用，修改后零模型费用自动重算。
                {state.data.total > 0
                  ? ` 当前已录入 ${state.data.total} 本期刊或会议（如 ${state.data.entries.slice(0, 3).map((e) => e.name ?? e.issn).filter(Boolean).join("、")}）。`
                  : " 当前尚未导入清单，可导入学校或课题组的 CSV（支持中科院分区、CCF 分级、JCR Q1–Q4 与影响因子）。"}
              </span>
            </div>
            <button className={state.data.total > 0 ? "ghost sm" : "primary sm"} onClick={() => setOpen(true)}>
              {state.data.total > 0 ? "导入 / 更新" : "导入 CSV"}
            </button>
          </div>
        )}
        <VenueSync />
      </div>

      {open && (
        <Modal title="导入期刊分级与影响因子" onClose={() => setOpen(false)} width={600}>
          <p className="tag" style={{ marginTop: 0 }}>
            支持 CSV 和 TSV。用 <code>name</code> 或 <code>issn</code> 匹配刊物，可填 <code>publisher</code> 和 <code>indexes</code>（多个用 <code>|</code> 分隔）。
            每个年度、学科和来源单独一行。填写 <code>tier</code> 或 <code>impact_factor</code> 时，可用 <code>system</code>、<code>year</code>、<code>subject</code>、<code>source</code> 记录出处。原有简表仍可导入。
          </p>
          <div className="row" style={{ gap: 8, marginBottom: 8, flexWrap: "wrap" }}>
            <label className="ghost sm" style={{ cursor: "pointer" }}>
              选择 CSV 文件
              <input type="file" accept=".csv,.tsv,.txt" hidden onChange={(e) => { void onFile(e.target.files); e.target.value = ""; }} />
            </label>
            <button className="ghost sm" type="button" onClick={() => { setCsv(SAMPLE_CSV); setError(null); }}>
              填入示例模板
            </button>
            <label className="tag" style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center" }}>
              <input type="checkbox" checked={mode === "replace"} onChange={(e) => setMode(e.target.checked ? "replace" : "merge")} />
              清空旧清单并替换（默认合并更新）
            </label>
          </div>
          <div className="form-row">
            <label htmlFor="venue-csv">CSV / TSV 内容</label>
            <textarea
              id="venue-csv"
              className="field"
              rows={8}
              value={csv}
              onChange={(e) => { setCsv(e.target.value); setError(null); }}
              placeholder={SAMPLE_CSV}
              style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontSize: 12 }}
            />
          </div>
          {state.state === "ready" && state.data.entries.length > 0 && (
            <div className="tag" style={{ marginBottom: 6 }}>
              已录入预览：{state.data.entries.slice(0, 6).map((item, idx) => (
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
            <button className="ghost" onClick={() => setOpen(false)}>取消</button>
            <button className="primary" disabled={busy} onClick={() => void submit()}>
              {busy ? <Wait inButton>正在导入…</Wait> : "保存并重算评分"}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
