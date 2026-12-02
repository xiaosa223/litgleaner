import { useEffect, useState } from "react";
import { api, type AcademicBrowserStatus, type AcademicSchoolEntry, type BrowserBridgeStatus } from "./api";
import { useI18n } from "./i18n";
import { useToast } from "./ui";
import { Wait } from "./Wait";

function AcademicBrowserBlock({ missingCount, onRetried }: { missingCount: number | null; onRetried: () => void }) {
  const toast = useToast();
  const { msg, t } = useI18n();
  const bs = msg.settings.browserSettings;
  const attentionLabels = bs.attention as Record<string, string>;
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
      toast(bs.savedToast);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : bs.saveFailed);
    } finally { setBusy(null); }
  };

  const openWindow = async (target: "portal" | "carsi" | "webvpn" | "focus") => {
    setBusy(target);
    try {
      const { ok } = await api.openAcademicBrowser(target);
      toast(ok ? bs.openedToast : bs.openMissingToast);
      const next = await api.academicBrowserStatus();
      syncForm(next);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : bs.openFailed);
    } finally { setBusy(null); }
  };

  const retryMissing = async () => {
    setBusy("retry");
    try {
      const { queued } = await api.retryMissingFulltext();
      toast(queued > 0 ? t(bs.retryQueuedToast, { queued }) : bs.retryEmptyToast);
      onRetried();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : bs.retryFailed);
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
    ? attentionLabels[status.attention_reason] ?? status.attention_reason : null;

  return (
    <>
      <h2 className="block-title">{bs.abSectionTitle}</h2>
      <div className="group">
        <div className="setting" style={{ alignItems: "flex-start" }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <b>{bs.abHeading}</b>
            <span className="d">
              {t(bs.abDescLead, { browser: status.browser_name ?? bs.abDefaultBrowser })}
              {status.running ? bs.abStateRunning : status.available ? bs.abStateAvailable : bs.abStateUnavailable}
            </span>
            {attentionText && <span className="d" style={{ color: "var(--warn)" }}>{attentionText}</span>}
          </div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
            {status.attention_reason && (
              <button className="primary sm" disabled={busy !== null} onClick={() => void openWindow("focus")}>
                {bs.abFocusBtn}
              </button>
            )}
            <button className="ghost sm" disabled={!status.available || busy !== null} onClick={() => void openWindow("portal")}>
              {busy === "portal" ? <Wait inButton>{bs.abOpeningBtn}</Wait> : bs.abOpenPortalBtn}
            </button>
          </div>
        </div>

        <div className="setting" style={{ display: "block" }}>
          <div className="form-pair">
            <div className="form-row">
              <label htmlFor="ab-school">{bs.schoolLabel}</label>
              <input id="ab-school" className="field" value={schoolQuery} placeholder={bs.schoolPlaceholder}
                onChange={(e) => { setSchoolQuery(e.target.value); if (!e.target.value.trim()) setSelectedSchool(null); }} />
              {schools.length > 0 && schoolQuery.trim() !== (selectedSchool ?? "") && (
                <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                  {schools.slice(0, 6).map((s) => (
                    <button key={s.name} type="button" className="ghost sm" onClick={() => pickSchool(s)}>
                      {s.name} ({s.school_type})
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="form-row">
              <label htmlFor="ab-inst">{bs.institutionLabel}</label>
              <input id="ab-inst" className="field" value={institution} placeholder={bs.institutionPlaceholder}
                onChange={(e) => setInstitution(e.target.value)} />
            </div>
          </div>

          <div className="form-pair">
            <div className="form-row">
              <label htmlFor="ab-webvpn">{bs.webvpnLabel}</label>
              <input id="ab-webvpn" className="field" value={webvpnHost} placeholder="https://webvpn.example.edu.cn"
                onChange={(e) => setWebvpnHost(e.target.value)} />
            </div>
            <div className="form-row">
              <label htmlFor="ab-ezproxy">{bs.ezproxyLabel}</label>
              <input id="ab-ezproxy" className="field" value={ezproxyPrefix} placeholder="https://ezproxy.lib.example/login?url="
                onChange={(e) => setEzproxyPrefix(e.target.value)} />
            </div>
          </div>

          <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
            <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={carsi} onChange={(e) => setCarsi(e.target.checked)} />
              {bs.carsiLabel}
            </label>
            <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={autoLaunch} onChange={(e) => setAutoLaunch(e.target.checked)} />
              {bs.autoLaunchLabel}
            </label>
            <button className="primary sm" style={{ marginLeft: "auto" }} disabled={busy !== null} onClick={() => void save()}>
              {busy === "save" ? <Wait inButton>{bs.savingBtn}</Wait> : bs.saveAbBtn}
            </button>
          </div>
        </div>

        {missingCount !== null && (
          <div className="setting">
            <div>
              <b>{bs.missingTitle}</b>
              <span className="d">{t(bs.missingDesc, { count: missingCount })}</span>
            </div>
            <button className={missingCount > 0 ? "primary sm" : "ghost sm"} disabled={busy !== null || missingCount === 0}
              onClick={() => void retryMissing()}>
              {busy === "retry" ? <Wait inButton>{bs.retryingBtn}</Wait> : missingCount > 0 ? t(bs.retryMissingBtn, { count: missingCount }) : bs.noMissingBtn}
            </button>
          </div>
        )}
      </div>
    </>
  );
}

export function BrowserBridgeSettings() {
  const toast = useToast();
  const { msg, t } = useI18n();
  const bs = msg.settings.browserSettings;
  const attentionLabels = bs.attention as Record<string, string>;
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
      toast(bs.bridgeSavedToast);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : bs.saveFailed);
    } finally { setSaving(false); }
  };

  const bridgeStateText = bridge
    ? bridge.connected
      ? t(bs.bridgeConnected, { client: bridge.client_label ? t(bs.bridgeClientSuffix, { label: bridge.client_label }) : "" })
      : bridge.paired
        ? bs.bridgePairedOffline
        : bs.bridgeDisconnected
    : "";

  return (
    <>
      <AcademicBrowserBlock missingCount={bridge?.missing_count ?? null} onRetried={loadBridge} />
      {bridge && (
        <>
          <h2 className="block-title">{bs.bridgeSectionTitle}</h2>
          <div className="group">
            <div className="setting">
              <div>
                <b>{t(bs.bridgeStatusHeading, { state: bridgeStateText })}</b>
                <span className="d">
                  {bs.bridgeExtensionDescLead}<code>web/browser-extension</code>{bs.bridgeExtensionVersionSuffix}
                  {bridge.attention_reason && t(bs.bridgeAttentionSuffix, { reason: attentionLabels[bridge.attention_reason] ?? bridge.attention_reason })}
                </span>
              </div>
              {bridge.connected && bridge.attention_reason && (
                <button className="ghost sm" onClick={() => void api.focusBrowserBridge().then((r) => toast(r.ok ? bs.bridgeFocusSuccess : bs.bridgeFocusDisconnected))}>
                  {bs.bridgeFocusBtn}
                </button>
              )}
            </div>
            <div className="setting" style={{ display: "block" }}>
              <div className="form-row">
                <label htmlFor="bb-template">
                  {bs.bridgeTemplateLabelPrefix}<code>{"{url}"}</code>{bs.bridgeTemplateLabelOr}<code>{"{doi}"}</code>{bs.bridgeTemplateLabelSuffix}
                </label>
                <input id="bb-template" className="field" value={template} placeholder="https://ezproxy.example/login?url={url}"
                  onChange={(e) => setTemplate(e.target.value)} />
              </div>
              <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "center" }}>
                <label className="tag" style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                  <input type="checkbox" checked={waitOffline} onChange={(e) => setWaitOffline(e.target.checked)} />
                  {bs.bridgeWaitOfflineLabel}
                </label>
                <button className="ghost sm" style={{ marginLeft: "auto" }} disabled={saving} onClick={() => void saveBridge()}>
                  {saving ? <Wait inButton>{bs.savingBtn}</Wait> : bs.bridgeSaveBtn}
                </button>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
