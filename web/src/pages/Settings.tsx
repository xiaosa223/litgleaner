// 设置：模型、外观、阅读偏好、花费。偏好存在浏览器里；模型配置存在本机服务；渠道等要等后端提供接口后再加。
import { useEffect, useState } from "react";
import { api } from "../api";
import { useI18n, isValidBcp47, READING_LANGUAGE_PRESETS, type UILanguage } from "../i18n";
import { ModelSetupForm } from "../ModelSetup";
import { LocalAgents } from "../AgentSettings";
import { BrowserBridgeSettings } from "../BrowserBridgeSettings";
import { VenueSettings } from "../VenueSettings";
import { taskSummary, type LocalGatewayView } from "../modelForm";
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

function SourcesSettings() {
  const toast = useToast();
  const { msg, t } = useI18n();
  const [state, reload] = useAsync(() => api.sources(), []);
  const [saving, setSaving] = useState<string | null>(null);
  if (state.state === "error") return null;

  const sourceMap = msg.settings.sources as Record<string, { name: string; desc: string }>;
  const toggle = async (name: string, next: boolean) => {
    setSaving(name);
    try {
      await api.saveSources({ [name]: next });
      const title = sourceMap[name]?.name ?? name;
      toast(t(next ? msg.settings.sourceEnabledToast : msg.settings.sourceDisabledToast, { name: title }));
      reload();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.settings.sourceSaveFailed);
    } finally {
      setSaving(null);
    }
  };

  return (
    <>
      <h2 className="block-title">{msg.settings.sourcesSection}</h2>
      <div className="group">
        {state.state === "loading" && <div className="setting"><span><Wait>{msg.settings.sourcesLoading}</Wait></span></div>}
        {state.state === "ready" && state.data.sources.map((item) => {
          const entry = sourceMap[item.name];
          const title = entry?.name ?? item.name;
          const desc = entry?.desc ?? item.adapter;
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
                {item.enabled ? (item.active ? msg.settings.sourceEnabledDisable : msg.settings.sourceEnabledNotReady) : msg.settings.sourceEnable}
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
  const { msg, t, errorText } = useI18n();
  const [state, reload] = useAsync(() => api.embeddings(), []);
  const [busy, setBusy] = useState(false);
  if (state.state === "error") return null;

  const run = async () => {
    setBusy(true);
    try {
      const res = await api.reembed();
      toast(t(msg.settings.embeddingToastDone, { created: res.created, reused: res.reused }));
      reload();
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.settings.embeddingToastFailed);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h2 className="block-title">{msg.settings.embeddingSection}</h2>
      <div className="group">
        {state.state === "loading" && <div className="setting"><span><Wait>{msg.settings.embeddingLoading}</Wait></span></div>}
        {state.state === "ready" && (() => {
          const runtimeInstalled = state.data.runtime_installed !== false;
          const canRun = runtimeInstalled && state.data.enabled;
          return (
            <div className="setting">
              <div>
                <b>{state.data.model ?? msg.settings.embeddingDefaultModel}</b>
                <span className="d">
                  {t(msg.settings.embeddingDesc, {
                    total: state.data.total_papers,
                    cached: state.data.cached,
                    pending: state.data.pending,
                  })}
                </span>
                {!runtimeInstalled && (
                  <span className="d" style={{ color: "var(--muted)" }}>{msg.settings.embeddingNotBundled}</span>
                )}
                {state.data.reason && runtimeInstalled && <span className="d">{state.data.reason}</span>}
              </div>
              {runtimeInstalled && (
                <button className={state.data.available && state.data.pending === 0 ? "ghost sm" : "primary sm"}
                  disabled={busy || !canRun} onClick={() => void run()}>
                  {busy
                    ? <Wait inButton>{msg.settings.embeddingBusyBtn}</Wait>
                    : !state.data.available
                      ? msg.settings.embeddingInitBtn
                      : state.data.pending > 0
                        ? t(msg.settings.embeddingBackfillBtn, { n: state.data.pending })
                        : msg.settings.embeddingVerifyBtn}
                </button>
              )}
            </div>
          );
        })()}
      </div>
    </>
  );
}

function AutostartSettings() {
  const toast = useToast();
  const { msg, t, errorText } = useI18n();
  const [state, reload] = useAsync(() => api.autostart(), []);
  const [versionState, reloadVersion] = useAsync(() => api.versionInfo(false), []);
  const [busy, setBusy] = useState(false);
  const [verBusy, setVerBusy] = useState(false);
  const [verRefresh, setVerRefresh] = useState<Awaited<ReturnType<typeof api.versionInfo>> | null>(null);

  const toggle = async () => {
    if (state.state !== "ready") return;
    const next = !state.data.enabled;
    setBusy(true);
    try {
      const saved = await api.saveAutostart(next);
      toast(saved.enabled ? msg.settings.autostartSavedOn : msg.settings.autostartSavedOff);
      reload();
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.settings.autostartFailed);
    } finally {
      setBusy(false);
    }
  };

  const version = verRefresh ?? (versionState.state === "ready" ? versionState.data : null);

  const toggleVersionCheck = async () => {
    if (!version) return;
    setVerBusy(true);
    try {
      const saved = await api.saveVersionCheck(!version.check_enabled);
      setVerRefresh(saved);
      reloadVersion();
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.settings.versionCheckFailed);
    } finally {
      setVerBusy(false);
    }
  };

  const checkNow = async () => {
    setVerBusy(true);
    try {
      const latest = await api.versionInfo(true);
      setVerRefresh(latest);
      if (latest.error) toast(latest.error);
      else toast(latest.update_available && latest.latest_version ? t(msg.settings.versionAvailable, { latest: latest.latest_version }) : msg.settings.versionUpToDate);
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.settings.versionCheckFailed);
    } finally {
      setVerBusy(false);
    }
  };

  if (state.state === "error" && versionState.state === "error") return null;

  return (
    <>
      <h2 className="block-title">{msg.settings.systemSection}</h2>
      <div className="group">
        {state.state === "loading" && <div className="setting"><span><Wait>{msg.settings.autostartTitle}</Wait></span></div>}
        {state.state === "ready" && (
          <div className="setting">
            <div>
              <b>{msg.settings.autostartTitle}</b>
              <span className="d">{msg.settings.autostartDesc}</span>
              {!state.data.supported && (
                <span className="d" style={{ color: "var(--muted)" }}>
                  {state.data.reason ?? msg.settings.autostartUnsupported}
                </span>
              )}
            </div>
            <button className={state.data.enabled ? "ghost sm" : "primary sm"}
              disabled={busy || !state.data.supported} onClick={() => void toggle()}>
              {state.data.enabled ? msg.settings.autostartDisable : msg.settings.autostartEnable}
            </button>
          </div>
        )}
        {version && (
          <div className="setting">
            <div>
              <b>{msg.settings.versionTitle}</b>
              <span className="d">{t(msg.settings.versionDesc, { version: version.current_version })}</span>
              {version.update_available && version.latest_version && (
                <span className="d" style={{ color: "var(--ok)" }}>
                  {t(msg.settings.versionAvailable, { latest: version.latest_version })}
                  {version.release_url && <> · <a className="link" href={version.release_url} target="_blank" rel="noopener noreferrer">{msg.settings.versionOpenRelease}</a></>}
                </span>
              )}
            </div>
            <div className="row" style={{ gap: 8 }}>
              <button className="ghost sm" disabled={verBusy} onClick={() => void checkNow()}>{msg.settings.versionCheckNow}</button>
              <button className={version.check_enabled ? "ghost sm" : "primary sm"} disabled={verBusy} onClick={() => void toggleVersionCheck()}>
                {version.check_enabled ? msg.settings.versionToggleOff : msg.settings.versionToggleOn}
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}

function DataDirSettings() {
  const toast = useToast();
  const { msg, t, errorText } = useI18n();
  const [state, reload] = useAsync(() => api.dataDir(), []);
  const [draft, setDraft] = useState("");
  const [copyExisting, setCopyExisting] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (state.state === "ready" && !draft) {
      setDraft(state.data.configured_path ?? state.data.current_path);
    }
  }, [state, draft]);

  if (state.state !== "ready") return null;

  const apply = async () => {
    const target = draft.trim();
    if (!target) return;
    setBusy(true);
    try {
      const saved = await api.saveDataDir({ path: target, copy_existing: copyExisting });
      toast(t(msg.settings.dataDirSaved, { path: saved.configured_path ?? target }));
      reload();
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.common.unknownError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="setting">
      <div style={{ flex: 1, minWidth: 0 }}>
        <b>{msg.settings.dataDirTitle}</b>
        <span className="d">{t(msg.settings.dataDirDesc, { path: state.data.current_path })}</span>
        {state.data.configured_path && state.data.configured_path !== state.data.current_path && (
          <span className="d" style={{ color: "var(--accent)" }}>
            {t(msg.settings.dataDirRestartHint, { path: state.data.configured_path })}
          </span>
        )}
        <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
          <input className="field" style={{ flex: 1, minWidth: 220 }} value={draft} placeholder={msg.settings.dataDirPlaceholder}
            onChange={(e) => setDraft(e.target.value)} />
          <button className="ghost sm" disabled={busy || !draft.trim()} onClick={() => void apply()}>
            {busy ? <Wait inButton>{msg.settings.dataDirBusy}</Wait> : msg.settings.dataDirApply}
          </button>
        </div>
        <label className="d" style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
          <input type="checkbox" checked={copyExisting} onChange={(e) => setCopyExisting(e.target.checked)} />
          {msg.settings.dataDirCopyExisting}
        </label>
      </div>
    </div>
  );
}

function PrincipleSettings() {
  const toast = useToast();
  const { msg, errorText } = useI18n();
  const [state, reload] = useAsync(() => api.principleSetting(), []);
  const [busy, setBusy] = useState(false);

  if (state.state !== "ready") return null;

  const toggle = async () => {
    setBusy(true);
    try {
      const saved = await api.savePrincipleSetting(!state.data.enabled);
      toast(saved.enabled ? msg.settings.principleSavedOn : msg.settings.principleSavedOff);
      reload();
    } catch (error) {
      toast(error instanceof Error ? errorText(error.message) : msg.common.unknownError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="setting">
      <div>
        <b>{msg.settings.principleTitle}</b>
        <span className="d">{msg.settings.principleDesc}</span>
      </div>
      <button className={state.data.enabled ? "ghost sm" : "primary sm"} disabled={busy} onClick={() => void toggle()}>
        {state.data.enabled ? msg.settings.principleDisable : msg.settings.principleEnable}
      </button>
    </div>
  );
}

/** 导出我的数据：只导出，不读回；用户写的、模型生成的、作者原文在文件里分开标明。 */
function ExportData() {
  const toast = useToast();
  const { msg } = useI18n();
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
      toast(cause instanceof Error ? cause.message : msg.settings.exportFailed);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="setting" id="export">
      <div>
        <b>{msg.settings.exportTitle}</b>
        <span className="d">{msg.settings.exportDesc}</span>
        <label className="d" style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6 }}>
          <input type="checkbox" checked={pdfs} onChange={(e) => setPdfs(e.target.checked)} />{msg.settings.exportWithPdfs}
        </label>
      </div>
      <button className="ghost" onClick={() => void run()} disabled={busy}>{busy ? <Wait inButton>{msg.settings.exportBusy}</Wait> : msg.settings.exportBtn}</button>
    </div>
  );
}

function ZoteroPublicSection() {
  const toast = useToast();
  const { msg, t } = useI18n();
  const [zoteroState, reloadZotero] = useAsync(() => api.zoteroStatus(), []);
  const [reviewState, reloadReviews] = useAsync(() => api.publicReviews("pending"), []);
  const [busy, setBusy] = useState(false);

  const zotero = zoteroState.state === "ready" ? zoteroState.data : null;
  const reviews = reviewState.state === "ready" ? reviewState.data : [];
  if (zoteroState.state === "error" && reviews.length === 0) return null;

  const toggleZotero = async () => {
    if (!zotero) return;
    setBusy(true);
    try {
      await api.saveZotero({ enabled: !zotero.enabled });
      reloadZotero();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.unknownError);
    } finally {
      setBusy(false);
    }
  };

  const authorize = async () => {
    setBusy(true);
    try {
      await api.authorizeZotero();
      reloadZotero();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.unknownError);
    } finally {
      setBusy(false);
    }
  };

  const decideReview = async (id: string, approve: boolean) => {
    setBusy(true);
    try {
      await (approve ? api.approvePublicReview(id) : api.rejectPublicReview(id));
      reloadReviews();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.unknownError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h2 className="block-title">{msg.settings.zoteroSection}</h2>
      <div className="group">
        {zotero && (
          <div className="setting">
            <div>
              <b>{msg.settings.zoteroTitle}</b>
              <span className="d">{msg.settings.zoteroDesc}</span>
              <span className="d" style={{ color: "var(--muted)" }}>
                {!zotero.running
                  ? msg.settings.zoteroNotRunning
                  : zotero.authorized
                    ? t(msg.settings.zoteroAuthorized, { collection: zotero.collection })
                    : zotero.detail ?? msg.settings.zoteroNotRunning}
              </span>
            </div>
            <div className="row" style={{ gap: 8 }}>
              {!zotero.authorized && (
                <button className="ghost sm" disabled={busy || !zotero.running} onClick={() => void authorize()}>
                  {msg.settings.zoteroAuthorize}
                </button>
              )}
              <button className={zotero.enabled ? "ghost sm" : "primary sm"} disabled={busy} onClick={() => void toggleZotero()}>
                {zotero.enabled ? msg.settings.zoteroDisable : msg.settings.zoteroEnable}
              </button>
            </div>
          </div>
        )}
        <div className="setting" style={{ alignItems: "flex-start" }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <b>{msg.settings.publicReviewTitle}</b>
            {reviews.length === 0 ? (
              <span className="d">{msg.settings.publicReviewEmpty}</span>
            ) : (
              <div className="work-list" style={{ marginTop: 8 }}>
                {reviews.map((item) => (
                  <div className="pcard" key={item.id}>
                    <div className="pcard-top">
                      <b>{item.rendered_title}</b>
                      <span className="tag">{item.channel} · {item.topic_id}</span>
                    </div>
                    <pre style={{ whiteSpace: "pre-wrap", font: "12px/1.5 var(--sans)", margin: "6px 0" }}>{item.rendered_body}</pre>
                    <div className="row" style={{ gap: 8 }}>
                      <button className="primary sm" disabled={busy} onClick={() => void decideReview(item.id, true)}>{msg.settings.publicReviewApprove}</button>
                      <button className="ghost sm" disabled={busy} onClick={() => void decideReview(item.id, false)}>{msg.settings.publicReviewReject}</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

export function Settings() {
  const { ui, reading, msg, t, errorText, setLanguage } = useI18n();
  const toast = useToast();
  const [theme, setTheme] = usePref<Theme>("theme", "system");
  const [view, setView] = usePref<View>("view", "pdf");
  const [mode, setMode] = useTranslateMode();
  const [costs] = useAsync(() => api.costs(), []);
  const [models, reloadModels] = useAsync(() => api.models(), []);
  const [editing, setEditing] = useState(false);
  const [gatewayDraft, setGatewayDraft] = useState<LocalGatewayView | null>(null);
  const [chatgptBusy, setChatgptBusy] = useState(false);
  const [chatgptAuthUrl, setChatgptAuthUrl] = useState<string | null>(null);
  const [readingDraft, setReadingDraft] = useState(reading);
  const [langBusy, setLangBusy] = useState(false);
  const [langError, setLangError] = useState<string | null>(null);
  useEffect(() => { setReadingDraft(reading); }, [reading]);
  const rows = models.state === "ready" ? taskSummary(models.data, ui).map((row) => {
    const provider = models.data.tasks.find((task) => task.task === row.task)?.provider;
    const agent = provider === "local_qoder"
      ? "Qoder"
      : provider === "local_codex"
        ? "Codex"
        : provider === "local_claude"
          ? "Claude"
          : provider === "local_acp_codex"
            ? "Codex (ACP)"
            : provider === "local_acp_claude"
              ? "Claude (ACP)"
              : provider === "local_acp_dsh"
                ? "DeepSeek Harness (ACP)"
                : null;
    const defaultLabel = msg.settings.defaultModelLabel;
    return agent ? { ...row, model: `${agent} · ${!row.model || row.model === "default" ? defaultLabel : row.model}` } : row;
  }) : [];
  const configured = rows.some((row) => row.status === "ready");
  const localGateway = models.state === "ready" ? (models.data.local_gateway ?? null) : null;
  const subAuth = models.state === "ready" ? (models.data.subscription_auth ?? null) : null;
  useEffect(() => {
    if (window.location.hash === "#export") document.getElementById("export")?.scrollIntoView({ block: "center" });
    if (window.location.hash === "#venues") document.getElementById("venues")?.scrollIntoView({ block: "center" });
  }, []);
  useEffect(() => {
    if (!subAuth?.login_in_progress) return;
    const timer = window.setInterval(() => { void api.chatgptStatus().then((s) => { if (!s.login_in_progress) reloadModels(); }, () => undefined); }, 1500);
    return () => window.clearInterval(timer);
  }, [subAuth?.login_in_progress, reloadModels]);
  const applyUiLanguage = async (nextUi: UILanguage) => {
    if (nextUi === ui || langBusy) return;
    setLangBusy(true); setLangError(null);
    try {
      const saved = await setLanguage(nextUi, readingDraft.trim() || reading);
      toast(t(msg.settings.readingLanguageSaved, saved));
    } catch (err) {
      setLangError(errorText(err instanceof Error ? err.message : "language_settings_save_failed"));
    } finally { setLangBusy(false); }
  };
  const applyReadingLanguage = async (nextReading: string) => {
    const candidate = nextReading.trim();
    if (!isValidBcp47(candidate)) { setLangError(msg.errors.language_reading_invalid); return; }
    setLangBusy(true); setLangError(null);
    try {
      const saved = await setLanguage(ui, candidate);
      toast(t(msg.settings.readingLanguageSaved, saved));
    } catch (err) {
      setLangError(errorText(err instanceof Error ? err.message : "language_settings_save_failed"));
    } finally { setLangBusy(false); }
  };
  const startChatgptLogin = async () => {
    setChatgptBusy(true);
    try {
      const res = await api.chatgptLogin();
      setChatgptAuthUrl(res.auth_url);
      window.open(res.auth_url, "_blank", "noopener,noreferrer");
      reloadModels();
    } catch (err) {
      toast(errorText(err instanceof Error ? err.message : "chatgpt_oauth_failed"));
    } finally { setChatgptBusy(false); }
  };
  const signOutChatgpt = async () => {
    setChatgptBusy(true);
    try { await api.chatgptLogout(); setChatgptAuthUrl(null); reloadModels(); }
    catch (err) { toast(errorText(err instanceof Error ? err.message : "unknownError")); }
    finally { setChatgptBusy(false); }
  };
  return (
    <div className="screen-in">
      <div className="screen-head"><h1>{msg.settings.title}</h1></div>

      <h2 className="block-title">{msg.settings.modelSection}</h2>
      <div className="group">
      <div className="setting">
        <div>
          <b>{msg.settings.llmTitle}</b>
          <span className="d">{msg.settings.llmDesc}</span>
        </div>
        <button className={configured ? "ghost" : "primary"} onClick={() => { setGatewayDraft(null); setEditing(true); }}>{configured ? msg.settings.editModel : msg.settings.configureModel}</button>
      </div>
      {localGateway && (
        <div className="setting">
          <div>
            <b>{msg.settings.magpieBannerTitle}</b>
            <span className="d">{t(msg.settings.magpieBannerDesc, { port: localGateway.port })}</span>
          </div>
          <button className="ghost sm" onClick={() => { setGatewayDraft(localGateway); setEditing(true); }}>{msg.settings.magpieUseBtn}</button>
        </div>
      )}
      {subAuth && (
        <div className="setting">
          <div>
            <b>{msg.settings.chatgptBannerTitle}</b>
            <span className="d">
              {subAuth.logged_in ? msg.settings.chatgptSignedIn : subAuth.login_in_progress ? msg.settings.chatgptSigningIn : msg.settings.chatgptSignedOut}
              {subAuth.error ? ` (${errorText(subAuth.error)})` : ""}
              {chatgptAuthUrl && !subAuth.logged_in && <> · <a className="link" href={chatgptAuthUrl} target="_blank" rel="noopener noreferrer">{msg.settings.chatgptOpenAuth}</a></>}
            </span>
          </div>
          {subAuth.logged_in ? (
            <button className="ghost sm" disabled={chatgptBusy} onClick={() => void signOutChatgpt()}>{msg.settings.chatgptLogout}</button>
          ) : (
            <button className="ghost sm" disabled={chatgptBusy} onClick={() => void startChatgptLogin()}>{msg.settings.chatgptContinue}</button>
          )}
        </div>
      )}
      {models.state === "error" && <p className="hint-line bad">{errorText(models.message)}</p>}
      {configured && (
        <div className="model-status" aria-label={msg.settings.modelStatusLabel}>
          {rows.map((row) => (
            <div key={row.task} style={{ display: "contents" }}>
              <span>{row.label}</span>
              <span className={row.status === "ready" ? "ok" : row.status}>
                {row.status === "ready" ? `${row.model ?? ""}${row.budget !== null ? t(msg.settings.dailyCapSuffix, { budget: row.budget }) : ""}`
                  : row.status === "demo" ? msg.settings.demoStatus : msg.settings.missingStatus}
              </span>
            </div>
          ))}
        </div>
      )}
      {editing && (
        <Modal title={msg.settings.modelModalTitle} onClose={() => { setEditing(false); setGatewayDraft(null); }} width={560}>
          <ModelSetupForm initialGateway={gatewayDraft} onCancel={() => { setEditing(false); setGatewayDraft(null); }} onSaved={() => { setEditing(false); setGatewayDraft(null); reloadModels(); }} />
        </Modal>
      )}
      </div>

      <LocalAgents onChanged={reloadModels} />

      <BrowserBridgeSettings />

      <SourcesSettings />

      <VenueSettings />

      <EmbeddingSettings />

      <AutostartSettings />

      <ZoteroPublicSection />

      <h2 className="block-title">{msg.settings.languageSection}</h2>
      <div className="group">
      <div className="setting">
        <div><b>{msg.settings.uiLanguageTitle}</b><span className="d">{msg.settings.uiLanguageDesc}</span></div>
        <Seg label={msg.settings.uiLanguageTitle} value={ui} onChange={(val) => void applyUiLanguage(val)} options={[["zh-CN", msg.settings.uiLanguageZh], ["en", msg.settings.uiLanguageEn]]} />
      </div>
      <div className="setting">
        <div>
          <b>{msg.settings.readingLanguageTitle}</b>
          <span className="d">{msg.settings.readingLanguageDesc}</span>
          <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
            <select aria-label={msg.settings.readingLanguageTitle} className="pick"
              value={READING_LANGUAGE_PRESETS.some((p) => p.code === readingDraft) ? readingDraft : ""}
              onChange={(e) => { if (e.target.value) setReadingDraft(e.target.value); }}>
              <option value="">{msg.settings.readingLanguageCustomOption}</option>
              {READING_LANGUAGE_PRESETS.map((p) => <option key={p.code} value={p.code}>{p.label}</option>)}
            </select>
            <input className="field" style={{ width: 170 }} value={readingDraft} placeholder={msg.settings.readingLanguagePlaceholder}
              onChange={(e) => { setReadingDraft(e.target.value); setLangError(null); }} />
            <button className="ghost sm" disabled={langBusy} onClick={() => void applyReadingLanguage(readingDraft)}>{msg.settings.readingLanguageSave}</button>
          </div>
          {langError && <p className="hint-line bad" role="alert">{langError}</p>}
        </div>
      </div>
      </div>

      <h2 className="block-title">{msg.settings.appearanceSection}</h2>
      <div className="group">
      <div className="setting">
        <div><b>{msg.settings.themeTitle}</b><span className="d">{msg.settings.themeDesc}</span></div>
        <Seg label={msg.settings.themeTitle} value={theme} onChange={setTheme} options={[["system", msg.settings.themeSystem], ["light", msg.settings.themeLight], ["dark", msg.settings.themeDark]]} />
      </div>
      </div>

      <h2 className="block-title">{msg.settings.readingSection}</h2>
      <div className="group">
      <div className="setting">
        <div><b>{msg.settings.defaultViewTitle}</b><span className="d">{msg.settings.defaultViewDesc}</span></div>
        <Seg label={msg.settings.defaultViewTitle} value={view} onChange={setView} options={[["pdf", msg.reader.pdfView], ["flow", msg.reader.flowView]]} />
      </div>
      <div className="setting">
        <div><b>{msg.settings.translateDefaultTitle}</b><span className="d">{msg.settings.translateDefaultDesc}</span></div>
        <Seg label={msg.settings.translateDefaultTitle} value={mode} onChange={setMode} options={[["off", msg.settings.translateOff], ["parallel", msg.settings.translateParallel], ["overlay", msg.settings.translateOverlay], ["column", msg.settings.translateColumn]]} />
      </div>
      <PrincipleSettings />
      </div>

      <h2 className="block-title">{msg.settings.dataSection}</h2>
      <div className="group">
      <DataDirSettings />
      <ExportData />
      </div>

      <h2 className="block-title">{msg.settings.costsSection}</h2>
      <div className="group">
      <div className="setting">
        <div><b>{msg.settings.costsMonthTitle}</b><span className="d">{msg.settings.costsMonthDesc}</span></div>
        <span style={{ fontVariantNumeric: "tabular-nums" }}>
          {costs.state === "ready" ? `$${costs.data.month_usd.toFixed(2)}` : costs.state === "error" ? msg.settings.costsLoadFailed : <Wait timer={false}>{msg.settings.costsLoading}</Wait>}
        </span>
      </div>
      </div>
    </div>
  );
}
