import { useState } from "react";
import { api } from "./api";
import { Modal, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

const SAMPLE_CSV = `name,issn,tier,impact_factor,aliases
IEEE Transactions on Pattern Analysis and Machine Intelligence,0162-8828,CCF-A,20.8,TPAMI
Advances in Neural Information Processing Systems,,CCF-A,,NeurIPS|NIPS
International Conference on Learning Representations,,CCF-A,,ICLR
Nature Communications,2041-1723,中科院一区,14.7,Nat Commun
Journal of Neural Engineering,1741-2560,中科院二区,3.7,JNE`;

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
      </div>

      {open && (
        <Modal title="导入期刊分级与影响因子" onClose={() => setOpen(false)} width={600}>
          <p className="tag" style={{ marginTop: 0 }}>
            支持逗号（CSV）或制表符（TSV），表头可含 <code>name</code>（刊名/会议名）、<code>issn</code>、<code>tier</code>（如 CCF-A、中科院一区、Q1）、<code>impact_factor</code>、<code>aliases</code>（简称用 <code>|</code> 分隔）。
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
