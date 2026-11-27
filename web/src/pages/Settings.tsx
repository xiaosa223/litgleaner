// 设置：模型、外观、阅读偏好、花费。偏好存在浏览器里；模型配置存在本机服务；渠道等要等后端提供接口后再加。
import { useEffect, useState } from "react";
import { api } from "../api";
import { ModelSetupForm } from "../ModelSetup";
import { LocalAgents } from "../AgentSettings";
import { BrowserBridgeSettings } from "../BrowserBridgeSettings";
import { VenueSettings } from "../VenueSettings";
import { taskSummary } from "../modelForm";
import { usePref, useTranslateMode } from "../prefs";
import type { View } from "../ReaderHeader";
import type { Theme } from "../theme";
import { Modal, useToast } from "../ui";
import { useAsync } from "../useAsync";
import { useIndicator } from "../useMotion";
import { Wait } from "../Wait";


function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: [T, string][]; onChange: (value: T) => void; label: string;
}) {
  const ref = useIndicator<HTMLDivElement>();
  return (
    <div className="seg" role="group" aria-label={label} ref={ref}>
      {options.map(([key, text]) => <button key={key} aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>)}
    </div>
  );
}

const SOURCE_LABELS: Record<string, [string, string]> = {
  openalex: ["OpenAlex", "综合学术检索、课题调研、引文扩展与篇数统计（免费免密钥）"],
  crossref: ["Crossref", "DOI 注册机构与期刊追踪（免费免密钥）"],
  semantic_scholar: ["Semantic Scholar", "计算机与跨学科检索、引文与参考文献扩展"],
  arxiv: ["arXiv", "物理、数学、计算机预印本"],
  openreview: ["OpenReview", "机器学习会议投稿与评审论文"],
  pubmed: ["PubMed", "生物医学文献"],
  europe_pmc: ["Europe PMC", "生命科学与开放获取预印本"],
  core: ["CORE", "全球开放知识库聚合（需配置 CORE_API_KEY）"],
  zotero: ["Zotero 本地文献库", "同步本机 Zotero 中新加入的文献"],
  academic_rss: ["RSS / Atom 订阅", "自定义期刊或检索提醒订阅源"],
};

function SourcesSettings() {
  const toast = useToast();
  const [state, reload] = useAsync(() => api.sources(), []);
  const [saving, setSaving] = useState<string | null>(null);
  if (state.state === "error") return null;

  const toggle = async (name: string, next: boolean) => {
    setSaving(name);
    try {
      await api.saveSources({ [name]: next });
      toast(next ? `已启用 ${SOURCE_LABELS[name]?.[0] ?? name}` : `已停用 ${SOURCE_LABELS[name]?.[0] ?? name}`);
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : "保存失败");
    } finally {
      setSaving(null);
    }
  };

  return (
    <>
      <h2 className="block-title">学术数据源</h2>
      <div className="group">
        {state.state === "loading" && <div className="setting"><span><Wait>正在读取数据源…</Wait></span></div>}
        {state.state === "ready" && state.data.sources.map((item) => {
          const [title, desc] = SOURCE_LABELS[item.name] ?? [item.name, item.adapter];
          const blocked = !item.enabled && !item.can_enable;
          return (
            <div className="setting" key={item.name}>
              <div>
                <b>{title}</b>
                <span className="d">{desc}</span>
                {item.reason && <span className="d" style={{ color: "var(--muted)" }}>{item.reason}</span>}
              </div>
              <button className={item.enabled ? "ghost sm" : "primary sm"} disabled={saving === item.name || blocked}
                onClick={() => void toggle(item.name, !item.enabled)}>
                {item.enabled ? (item.active ? "已启用 · 停用" : "已开启（未就绪）") : "启用"}
              </button>
            </div>
          );
        })}
      </div>
    </>
  );
}

function EmbeddingSettings() {
  const toast = useToast();
  const [state, reload] = useAsync(() => api.embeddings(), []);
  const [busy, setBusy] = useState(false);
  if (state.state === "error") return null;

  const run = async () => {
    setBusy(true);
    try {
      const res = await api.reembed();
      toast(`向量计算完成：新增 ${res.created} 篇，复用 ${res.reused} 篇`);
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : "向量计算失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h2 className="block-title">本地语义向量</h2>
      <div className="group">
        {state.state === "loading" && <div className="setting"><span><Wait>正在检查本地向量…</Wait></span></div>}
        {state.state === "ready" && (
          <div className="setting">
            <div>
              <b>{state.data.model ?? "本地嵌入模型"}</b>
              <span className="d">
                用于全库搜索混排、问答跨论文召回与相似论文发现，在本机离线运行，不消耗大模型费用。
                {` 文库共 ${state.data.total_papers} 篇，已缓存 ${state.data.cached} 篇，待计算 ${state.data.pending} 篇。`}
              </span>
              {state.data.reason && <span className="d">{state.data.reason}</span>}
            </div>
            <button className={state.data.available && state.data.pending === 0 ? "ghost sm" : "primary sm"}
              disabled={busy || !state.data.enabled} onClick={() => void run()}>
              {busy ? <Wait inButton>正在计算…</Wait> : !state.data.available ? "下载并初始化" : state.data.pending > 0 ? `补算 ${state.data.pending} 篇` : "重新核验"}
            </button>
          </div>
        )}
      </div>
    </>
  );
}

/** 导出我的数据：只导出，不读回；用户写的、模型生成的、作者原文在文件里分开标明。 */
function ExportData() {
  const toast = useToast();
  const [pdfs, setPdfs] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const blob = await api.exportMine(pdfs);
      const url = URL.createObjectURL(blob);
      const link = Object.assign(document.createElement("a"), { href: url, download: "litgleaner-export.zip" });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "导出失败，请重试");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="setting" id="export">
      <div>
        <b>导出我的数据</b>
        <span className="d">每篇论文、每个概念一个 Markdown 文件：笔记和高亮、你写的回答（含每次修改）、评价、掌握程度，另附 BibTeX。不调用模型。</span>
        <label className="d" style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
          <input type="checkbox" checked={pdfs} onChange={(e) => setPdfs(e.target.checked)} />一并导出 PDF（文件会大很多）
        </label>
      </div>
      <button className="ghost" onClick={() => void run()} disabled={busy}>{busy ? <Wait inButton>正在打包…</Wait> : "导出 zip"}</button>
    </div>
  );
}

export function Settings() {
  const [theme, setTheme] = usePref<Theme>("theme", "system");
  const [view, setView] = usePref<View>("view", "pdf");
  const [mode, setMode] = useTranslateMode();
  const [costs] = useAsync(() => api.costs(), []);
  const [models, reloadModels] = useAsync(() => api.models(), []);
  const [editing, setEditing] = useState(false);
  const rows = models.state === "ready" ? taskSummary(models.data).map((row) => {
    const provider = models.data.tasks.find((task) => task.task === row.task)?.provider;
    const agent = provider === "local_qoder" ? "Qoder" : provider === "local_codex" ? "Codex" : provider === "local_claude" ? "Claude" : null;
    return agent ? { ...row, model: `${agent} · ${!row.model || row.model === "default" ? "默认模型" : row.model}` } : row;
  }) : [];
  const configured = rows.some((row) => row.status === "ready");
  useEffect(() => {
    if (window.location.hash === "#export") document.getElementById("export")?.scrollIntoView({ block: "center" });
    if (window.location.hash === "#venues") document.getElementById("venues")?.scrollIntoView({ block: "center" });
  }, []);
  return (
    <div className="screen-in">
      <div className="screen-head"><h1>设置</h1></div>

      <h2 className="block-title">模型</h2>
      <div className="group">
      <div className="setting">
        <div>
          <b>大模型</b>
          <span className="d">翻译、提问、每日推荐要用到。不配置也能打开 PDF、高亮、记笔记和检索；第一次用到时也会提示你配置。</span>
        </div>
        <button className={configured ? "ghost" : "primary"} onClick={() => setEditing(true)}>{configured ? "修改" : "配置模型"}</button>
      </div>
      {models.state === "error" && <p className="hint-line bad">{models.message}</p>}
      {configured && (
        <div className="model-status" aria-label="各功能使用的模型">
          {rows.map((row) => (
            <div key={row.task} style={{ display: "contents" }}>
              <span>{row.label}</span>
              <span className={row.status === "ready" ? "ok" : row.status}>
                {row.status === "ready" ? `${row.model ?? ""}${row.budget !== null ? ` · 每天最多 $${row.budget}` : ""}`
                  : row.status === "demo" ? "演示模式（不调用真实模型）" : "未配置"}
              </span>
            </div>
          ))}
        </div>
      )}
      {editing && (
        <Modal title="配置模型" onClose={() => setEditing(false)} width={560}>
          <ModelSetupForm onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); reloadModels(); }} />
        </Modal>
      )}
      </div>

      <LocalAgents onChanged={reloadModels} />

      <BrowserBridgeSettings />

      <SourcesSettings />

      <VenueSettings />

      <EmbeddingSettings />

      <h2 className="block-title">外观</h2>
      <div className="group">
      <div className="setting">
        <div><b>主题</b><span className="d">跟随系统时，随系统的浅色、深色切换</span></div>
        <Seg label="主题" value={theme} onChange={setTheme} options={[["system", "跟随系统"], ["light", "浅色"], ["dark", "深色"]]} />
      </div>
      </div>

      <h2 className="block-title">阅读</h2>
      <div className="group">
      <div className="setting">
        <div><b>打开论文时的视图</b><span className="d">原版保留 PDF 版式；段落视图重排文字，适合小屏</span></div>
        <Seg label="视图" value={view} onChange={setView} options={[["pdf", "原版"], ["flow", "段落"]]} />
      </div>
      <div className="setting">
        <div><b>打开论文时显示</b><span className="d">原版视图下支持并排和覆盖，窄屏或段落视图自动退回覆盖或双栏对照；未翻译的段落需点击翻译</span></div>
        <Seg label="翻译" value={mode} onChange={setMode} options={[["off", "原文"], ["parallel", "并排"], ["overlay", "覆盖"], ["column", "对照"]]} />
      </div>
      </div>

      <h2 className="block-title">数据</h2>
      <div className="group">
      <ExportData />
      </div>

      <h2 className="block-title">模型花费</h2>
      <div className="group">
      <div className="setting">
        <div><b>本月累计</b><span className="d">翻译、讲解、提问等用到模型的操作</span></div>
        <span style={{ fontVariantNumeric: "tabular-nums" }}>
          {costs.state === "ready" ? `$${costs.data.month_usd.toFixed(2)}` : costs.state === "error" ? "读取失败" : <Wait timer={false}>读取中</Wait>}
        </span>
      </div>
      </div>
    </div>
  );
}
