import { useEffect, useState } from "react";
import { api, type AcademicBrowserStatus, type AcademicSchoolEntry, type BrowserBridgeStatus } from "./api";
import { useToast } from "./ui";
import { Wait } from "./Wait";

const ATTENTION_LABELS: Record<string, string> = {
  captcha: "检测到人机验证，等待在浏览器中手工完成",
  "sign-in": "需要登录学校或出版商账号",
  "institution-required": "需要选择或登录所属机构订阅",
  "site-access": "请在浏览器扩展中授予网站访问权限",
  disconnected: "浏览器扩展暂时离线",
  timeout: "等待浏览器取文超时",
};

function AcademicBrowserBlock({ missingCount, onRetried }: { missingCount: number | null; onRetried: () => void }) {
  const toast = useToast();
  const [status, setStatus] = useState<AcademicBrowserStatus | null>(null);
  const [hidden, setHidden] = useState(false);
  const [institution, setInstitution] = useState("");
  const [schoolQuery, setSchoolQuery] = useState("");
  const [schools, setSchools] = useState<AcademicSchoolEntry[]>([]);
  const [selectedSchool, setSelectedSchool] = useState<string | null>(null);
  const [webvpnHost, setWebvpnHost] = useState("");
  const [ezproxyPrefix, setEzproxyPrefix] = useState("");
  const [carsi, setCarsi] = useState(false);
  const [autoLaunch, setAutoLaunch] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const syncForm = (data: AcademicBrowserStatus) => {
    setStatus(data);
    setInstitution(data.institution ?? "");
    setSelectedSchool(data.school);
    setSchoolQuery(data.school ?? "");
    setWebvpnHost(data.webvpn_host ?? "");
    setEzproxyPrefix(data.ezproxy_prefix ?? "");
    setCarsi(data.carsi_enabled);
    setAutoLaunch(data.auto_launch);
  };

  useEffect(() => {
    let alive = true;
    api.academicBrowserStatus().then(
      (data) => { if (alive) syncForm(data); },
      () => { if (alive) setHidden(true); },
    );
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (hidden) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      api.searchAcademicSchools(schoolQuery.trim(), 12).then(
        (list) => { if (alive) setSchools(list); },
        () => undefined,
      );
    }, 180);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [schoolQuery, hidden]);

  if (hidden || !status) return null;

  const save = async () => {
    setBusy("save");
    try {
      const next = await api.saveAcademicBrowserSettings({
        institution: institution.trim() || null,
        school: selectedSchool || null,
        webvpn_host: webvpnHost.trim() || null,
        ezproxy_prefix: ezproxyPrefix.trim() || null,
        carsi_enabled: carsi,
        auto_launch: autoLaunch,
      });
      syncForm(next);
      toast("已保存拾穗学术浏览器设置");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "保存失败");
    } finally { setBusy(null); }
  };

  const openWindow = async (target: "portal" | "carsi" | "webvpn" | "focus") => {
    setBusy(target);
    try {
      const { ok } = await api.openAcademicBrowser(target);
      toast(ok ? "已在拾穗学术浏览器中打开" : "未找到可用桌面浏览器或未打开窗口");
      const next = await api.academicBrowserStatus();
      syncForm(next);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "打开学术浏览器失败");
    } finally { setBusy(null); }
  };

  const retryMissing = async () => {
    setBusy("retry");
    try {
      const { queued } = await api.retryMissingFulltext();
      toast(queued > 0 ? `已将 ${queued} 篇缺原文论文重新排队，将自动尝试开放获取与学校浏览器` : "当前没有待补抓的缺失原文");
      onRetried();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "触发补抓失败");
    } finally { setBusy(null); }
  };

  const pickSchool = (entry: AcademicSchoolEntry) => {
    setSelectedSchool(entry.name);
    setSchoolQuery(entry.name);
    if (!institution.trim()) setInstitution(entry.name);
    if (entry.school_type === "ezproxy") {
      setEzproxyPrefix(entry.host);
      setWebvpnHost("");
    } else {
      setWebvpnHost(entry.host);
      setEzproxyPrefix("");
    }
  };

  const attentionText = status.attention_reason
    ? ATTENTION_LABELS[status.attention_reason] ?? status.attention_reason : null;

  return (
    <>
      <h2 className="block-title">学术浏览与自动取文</h2>
      <div className="group">
        <div className="setting" style={{ alignItems: "flex-start" }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <b>拾穗内置学术浏览器（免插件、免外部 Key）</b>
            <span className="d">
              直连开放获取（arXiv、Zenodo、Unpaywall、OpenAIRE 等）拿不到 PDF 时，自动用本机正版{" "}
              {status.browser_name ?? "Chrome / Edge"} 的独立持久配置目录（不读取个人配置与钥匙串）登录学校与出版商并下载原文；遇到统一身份认证密码页或人机验证时立即暂停交给你处理。
              {status.running ? " 当前浏览器窗口运行中。" : status.available ? " 需要时自动启动，也可先手动打开预登录学校。" : " 未在本机检测到 Chrome / Edge / Chromium / Brave。"}
            </span>
            {attentionText && <span className="d" style={{ color: "var(--warn)" }}>{attentionText}</span>}
          </div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
            {status.attention_reason && (
              <button className="primary sm" disabled={busy !== null} onClick={() => void openWindow("focus")}>
                切到学术浏览器窗口
              </button>
            )}
            <button className="ghost sm" disabled={!status.available || busy !== null} onClick={() => void openWindow("portal")}>
              {busy === "portal" ? <Wait inButton>打开中…</Wait> : "打开预登录学校"}
            </button>
          </div>
        </div>

        <div className="setting" style={{ display: "block" }}>
          <div className="form-pair">
            <div className="form-row">
              <label htmlFor="ab-school">所属高校 / 图书馆路由（内置 147 所院校 WebVPN / EZproxy 自动识别）</label>
              <input id="ab-school" className="field" value={schoolQuery} placeholder="输入学校名或拼音/关键词搜索"
                onChange={(e) => { setSchoolQuery(e.target.value); if (!e.target.value.trim()) setSelectedSchool(null); }} />
              {schools.length > 0 && schoolQuery.trim() !== (selectedSchool ?? "") && (
                <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                  {schools.slice(0, 6).map((s) => (
                    <button key={s.name} type="button" className="ghost sm" onClick={() => pickSchool(s)}>
                      {s.name}（{s.school_type}）
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="form-row">
              <label htmlFor="ab-inst">出版商登录检索用机构名（英文或中文，如 Peking University）</label>
              <input id="ab-inst" className="field" value={institution} placeholder="用于 OpenAthens / WAYF 自动选校"
                onChange={(e) => setInstitution(e.target.value)} />
            </div>
          </div>

          <div className="form-pair">
            <div className="form-row">
              <label htmlFor="ab-webvpn">WebVPN 地址（可选，如 https://webvpn.tsinghua.edu.cn）</label>
              <input id="ab-webvpn" className="field" value={webvpnHost} placeholder="https://webvpn.example.edu.cn"
                onChange={(e) => setWebvpnHost(e.target.value)} />
            </div>
            <div className="form-row">
              <label htmlFor="ab-ezproxy">EZproxy 前缀（可选，如 https://ezproxy.example/login?url=）</label>
              <input id="ab-ezproxy" className="field" value={ezproxyPrefix} placeholder="https://ezproxy.lib.example/login?url="
                onChange={(e) => setEzproxyPrefix(e.target.value)} />
            </div>
          </div>

          <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
            <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={carsi} onChange={(e) => setCarsi(e.target.checked)} />
              启用 CARSI 预认证入口
            </label>
            <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={autoLaunch} onChange={(e) => setAutoLaunch(e.target.checked)} />
              需要取全文时自动启动学术浏览器
            </label>
            <button className="primary sm" style={{ marginLeft: "auto" }} disabled={busy !== null} onClick={() => void save()}>
              {busy === "save" ? <Wait inButton>保存中…</Wait> : "保存学术浏览器设置"}
            </button>
          </div>
        </div>

        {missingCount !== null && (
          <div className="setting">
            <div>
              <b>补抓文库中缺失的 PDF 原文</b>
              <span className="d">
                将已入库或课题相关但暂无 PDF 的论文（共 {missingCount} 篇，不含无 DOI/arXiv 标识的条目）重新送入开放获取与学校浏览器下载流程，零大模型费用。
              </span>
            </div>
            <button className={missingCount > 0 ? "primary sm" : "ghost sm"} disabled={busy !== null || missingCount === 0}
              onClick={() => void retryMissing()}>
              {busy === "retry" ? <Wait inButton>正在排队…</Wait> : missingCount > 0 ? `重新下载缺失原文（${missingCount} 篇）` : "暂无缺失"}
            </button>
          </div>
        )}
      </div>
    </>
  );
}

export function BrowserBridgeSettings() {
  const toast = useToast();
  const [bridge, setBridge] = useState<BrowserBridgeStatus | null>(null);
  const [template, setTemplate] = useState("");
  const [waitOffline, setWaitOffline] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadBridge = () => {
    api.browserBridgeStatus().then(
      (data) => {
        setBridge(data);
        setTemplate(data.proxy_url_template ?? "");
        setWaitOffline(data.wait_when_disconnected);
      },
      () => setBridge(null),
    );
  };

  useEffect(() => { loadBridge(); }, []);

  const saveBridge = async () => {
    setSaving(true);
    try {
      const updated = await api.saveBrowserBridgeSettings({
        proxy_url_template: template.trim() || null,
        wait_when_disconnected: waitOffline,
      });
      setBridge((prev) => (prev ? { ...prev, ...updated } : { ...updated, missing_count: 0 }));
      toast("已保存扩展桥接设置");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "保存失败");
    } finally { setSaving(false); }
  };

  return (
    <>
      <AcademicBrowserBlock missingCount={bridge?.missing_count ?? null} onRetried={loadBridge} />
      {bridge && (
        <>
          <h2 className="block-title">日常浏览器扩展桥接（可选）</h2>
          <div className="group">
            <div className="setting">
              <div>
                <b>扩展状态：{bridge.connected ? `已连接${bridge.client_label ? `（${bridge.client_label}）` : ""}` : bridge.paired ? "已配对但当前未连接" : "未连接（不启用时会自动跳过）"}</b>
                <span className="d">
                  如希望直接复用日常 Chrome / Edge 标签页会话，可在扩展页加载 <code>web/browser-extension</code>（0.5.0）。
                  {bridge.attention_reason && ` 当前状态：${ATTENTION_LABELS[bridge.attention_reason] ?? bridge.attention_reason}。`}
                </span>
              </div>
              {bridge.connected && bridge.attention_reason && (
                <button className="ghost sm" onClick={() => void api.focusBrowserBridge().then((r) => toast(r.ok ? "已切换到等待处理的浏览器标签页" : "扩展未连接"))}>
                  切到浏览器标签页
                </button>
              )}
            </div>
            <div className="setting" style={{ display: "block" }}>
              <div className="form-row">
                <label htmlFor="bb-template">学校 WebVPN / EZproxy 链接模板（可选，需包含 <code>{"{url}"}</code> 或 <code>{"{doi}"}</code>）</label>
                <input id="bb-template" className="field" value={template} placeholder="https://ezproxy.example/login?url={url}"
                  onChange={(e) => setTemplate(e.target.value)} />
              </div>
              <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
                <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                  <input type="checkbox" checked={waitOffline} onChange={(e) => setWaitOffline(e.target.checked)} />
                  扩展离线时挂起取文等待重连
                </label>
                <button className="ghost sm" style={{ marginLeft: "auto" }} disabled={saving} onClick={() => void saveBridge()}>
                  {saving ? <Wait inButton>保存中…</Wait> : "保存桥接设置"}
                </button>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
