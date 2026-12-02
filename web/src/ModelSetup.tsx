// 模型配置表单：设置页和“第一次用到模型时”的原地弹窗共用（第 15.5 节）。
// 先实际测试一次连接再保存；key 只提交给本机服务存进系统钥匙串，界面不回显。
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import {
  applyGateway, applyPreset, catalogSource, chooseModel, formFromSettings, localizedPresets, localizedTasks, preset,
  probeCeiling, probeText, taskLabel, toBody, USER_INITIATED_TASKS,
  type CatalogModel, type LocalGatewayView, type ModelForm, type ModelSettingsView, type ModelTask, type PresetId,
  type SubscriptionAuthView,
} from "./modelForm";
import { Modal } from "./ui";
import { Wait } from "./Wait";

const message = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);

function Field({ id, label, hint, children }: { id: string; label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="form-row">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && <div className="tag" id={`${id}-hint`}>{hint}</div>}
    </div>
  );
}

const Link = ({ href, children }: { href: string; children: ReactNode }) =>
  <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;

export function ModelSetupForm({ focusTask, initialGateway, onSaved, onCancel }: {
  focusTask?: string; initialGateway?: LocalGatewayView | null; onSaved: (view: ModelSettingsView) => void; onCancel: () => void;
}) {
  const { ui, msg, t, errorText } = useI18n();
  const [form, setForm] = useState<ModelForm | null>(null);
  const [gateway, setGateway] = useState<LocalGatewayView | null>(initialGateway ?? null);
  const [subAuth, setSubAuth] = useState<SubscriptionAuthView | null>(null);
  const [oauthUrl, setOauthUrl] = useState<string | null>(null);
  const [oauthBusy, setOauthBusy] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"test" | "save" | null>(null);
  const [status, setStatus] = useState<{ text: string; bad: boolean } | null>(null);
  const [failedProbe, setFailedProbe] = useState(false);
  const [catalog, setCatalog] = useState<{ models: CatalogModel[]; state: "idle" | "loading" | "ok" | "failed" }>({ models: [], state: "idle" });
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);

  // 地址和 key 齐全后自动拉模型列表；输入停顿半秒再请求，旧请求的结果丢弃
  const source = form ? catalogSource(form) : null;
  const sourceKey = source ? JSON.stringify(source) : "";
  useEffect(() => {
    if (!sourceKey) { setCatalog({ models: [], state: "idle" }); return; }
    let alive = true;
    setCatalog((current) => ({ ...current, state: "loading" }));
    const timer = window.setTimeout(() => {
      api.listModels(JSON.parse(sourceKey)).then(
        (result) => alive && setCatalog({ models: result.models, state: result.code || result.models.length === 0 ? "failed" : "ok" }),
        () => alive && setCatalog({ models: [], state: "failed" }),
      );
    }, 500);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [sourceKey]);

  useEffect(() => {
    let alive = true;
    api.models().then(
      (view) => {
        if (!alive) return;
        const base = formFromSettings(view);
        setGateway(initialGateway ?? view.local_gateway ?? null);
        setSubAuth(view.subscription_auth ?? null);
        setForm(initialGateway ? applyGateway(base, initialGateway) : base);
      },
      (error: unknown) => alive && setLoadError(errorText(message(error, msg.common.unknownError))),
    );
    return () => { alive = false; };
  }, [errorText, initialGateway, msg.common.unknownError]);

  useEffect(() => {
    if (!subAuth?.login_in_progress) return;
    const timer = window.setInterval(() => {
      void api.chatgptStatus().then((next) => { if (mounted.current) setSubAuth(next); }, () => undefined);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [subAuth?.login_in_progress]);

  if (loadError) return <><p className="hint-line bad" role="alert">{loadError}</p><div className="dialog-actions"><button className="ghost" onClick={onCancel}>{msg.common.close}</button></div></>;
  if (!form) return <p className="tag"><Wait>{msg.common.loading}</Wait></p>;

  const item = preset(form.preset, ui);
  const presets = localizedPresets(ui);
  const tasksList = localizedTasks(ui);
  const isSubscription = form.protocol === "openai_chatgpt_plan";
  const allowedSubscriptionTasks: readonly string[] =
    subAuth?.allowed_tasks?.length ? subAuth.allowed_tasks : USER_INITIATED_TASKS;
  const update = (patch: Partial<ModelForm>) => {
    setForm({ ...form, ...patch });
    setStatus(null);
    setFailedProbe(false);
  };
  const toggle = (task: ModelTask) => {
    if (isSubscription && !allowedSubscriptionTasks.includes(task)) return;
    update({ tasks: form.tasks.includes(task) ? form.tasks.filter((itemTask) => itemTask !== task) : [...form.tasks, task] });
  };
  const useGateway = () => {
    if (!gateway) return;
    setForm(applyGateway(form, gateway));
    setStatus(null);
    setFailedProbe(false);
  };
  const startLogin = async () => {
    setOauthBusy(true);
    try {
      const res = await api.chatgptLogin();
      setOauthUrl(res.auth_url);
      window.open(res.auth_url, "_blank", "noopener,noreferrer");
      setSubAuth(await api.chatgptStatus());
    } catch (err) {
      setStatus({ text: errorText(message(err, "chatgpt_oauth_failed")), bad: true });
    } finally { if (mounted.current) setOauthBusy(false); }
  };
  const logoutPlan = async () => {
    setOauthBusy(true);
    try { setSubAuth(await api.chatgptLogout()); setOauthUrl(null); }
    catch (err) { setStatus({ text: errorText(message(err, msg.common.unknownError)), bad: true }); }
    finally { if (mounted.current) setOauthBusy(false); }
  };

  const save = async (skipTest: boolean) => {
    const result = toBody(form);
    if (!result.ok) { setStatus({ text: result.error, bad: true }); return; }
    try {
      if (!skipTest) {
        setBusy("test");
        setStatus({ text: msg.common.testing, bad: false });
        const probe = await api.testModel(result.body);
        if (!probe.ok) {
          setStatus({ text: errorText(probe.code ?? probeText(probe)), bad: true });
          setFailedProbe(true);
          return;
        }
        setStatus({ text: probeText(probe), bad: false });
      }
      setBusy("save");
      const saved = await api.saveModel(result.body);
      // 用户在测试或保存途中关掉了窗口：设置已保存，但不再继续刚才的操作
      if (mounted.current) onSaved(saved);
    } catch (error) {
      if (mounted.current) setStatus({ text: errorText(message(error, msg.common.unknownError)), bad: true });
    } finally {
      if (mounted.current) setBusy(null);
    }
  };

  return (
    <div className="model-setup">
      {gateway && (
        <div className="setting" style={{ marginBottom: 12, padding: "10px 12px", border: "1px solid var(--line)", borderRadius: 8 }}>
          <div>
            <b>{msg.settings.magpieBannerTitle}</b>
            <div className="tag">{t(msg.settings.magpieBannerDesc, { port: gateway.port })}</div>
          </div>
          <button type="button" className="ghost sm" onClick={useGateway}>{msg.settings.magpieUseBtn}</button>
        </div>
      )}
      <div role="radiogroup" aria-label={msg.modelSetup.providerGroup} className="preset-grid">
        {presets.map((p) => (
          <button key={p.id} role="radio" aria-checked={form.preset === p.id} className="preset"
            onClick={() => form.preset !== p.id && update(applyPreset(form, p.id as PresetId))}>
            <b>{p.name}</b><span>{p.note}</span>
          </button>
        ))}
      </div>

      {isSubscription ? (
        <div className="form-row" style={{ padding: "10px 12px", border: "1px solid var(--line)", borderRadius: 8 }}>
          <b>{msg.settings.chatgptBannerTitle}</b>
          <div className="tag" style={{ marginTop: 4 }}>
            {subAuth?.logged_in ? msg.settings.chatgptSignedIn : subAuth?.login_in_progress ? msg.settings.chatgptSigningIn : msg.settings.chatgptSignedOut}
            {oauthUrl && !subAuth?.logged_in && <> · <a className="link" href={oauthUrl} target="_blank" rel="noopener noreferrer">{msg.settings.chatgptOpenAuth}</a></>}
          </div>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            {subAuth?.logged_in ? (
              <button type="button" className="ghost sm" disabled={oauthBusy} onClick={() => void logoutPlan()}>{msg.settings.chatgptLogout}</button>
            ) : (
              <button type="button" className="primary sm" disabled={oauthBusy} onClick={() => void startLogin()}>{msg.settings.chatgptContinue}</button>
            )}
          </div>
          <div className="tag" style={{ marginTop: 6 }}>{t(msg.settings.chatgptTaskNotice, { tasks: allowedSubscriptionTasks.map((task) => taskLabel(task, ui)).join(", ") })}</div>
        </div>
      ) : (
        <>
          {item.id === "custom" && (
            <Field id="ms-url" label={msg.modelSetup.baseUrlLabel} hint={msg.modelSetup.baseUrlHint}>
              <input id="ms-url" aria-describedby="ms-url-hint" className="field" value={form.baseUrl} onChange={(e) => update({ baseUrl: e.target.value })} />
            </Field>
          )}
          <Field id="ms-key" label={item.needsKey ? msg.modelSetup.apiKeyLabel : msg.modelSetup.apiKeyOptionalLabel}
            hint={<>{form.keySaved ? t(msg.modelSetup.keySavedHint, { hint: form.keyHint ?? "****" }) : msg.modelSetup.keyLocalHint}
              {item.keyUrl && <> <Link href={item.keyUrl}>{t(msg.modelSetup.officialSite, { name: item.name })}</Link></>}</>}>
            <input id="ms-key" aria-describedby="ms-key-hint" className="field" type="password" autoComplete="off" value={form.apiKey}
              placeholder={form.keySaved ? "••••" : ""} onChange={(e) => update({ apiKey: e.target.value })} />
          </Field>
        </>
      )}
      <Field id="ms-model" label={msg.modelSetup.modelLabel} hint={
        catalog.state === "loading" ? <Wait>{msg.modelSetup.modelHintLoading}</Wait> :
        catalog.state === "ok" ? t(msg.modelSetup.modelHintOk, { n: catalog.models.length }) :
        catalog.state === "failed" ? t(msg.modelSetup.modelHintFailed, { hint: item.modelHint }) :
        t(msg.modelSetup.modelHintIdle, { prefix: item.id === "custom" ? msg.modelSetup.urlAndPrefix : "", hint: item.modelHint })}>
        <input id="ms-model" aria-describedby="ms-model-hint" className="field" list="ms-model-list" autoComplete="off"
          value={form.model} onChange={(e) => { setForm(chooseModel(form, catalog.models, e.target.value)); setStatus(null); setFailedProbe(false); }} />
        <datalist id="ms-model-list">
          {catalog.models.map((m) => <option key={m.id} value={m.id} />)}
        </datalist>
      </Field>
      {!isSubscription && (
        <>
          <div className="form-pair">
            <Field id="ms-in" label={msg.modelSetup.inputPriceLabel}>
              <input id="ms-in" className="field" inputMode="decimal" value={form.inputPrice} onChange={(e) => update({ inputPrice: e.target.value })} />
            </Field>
            <Field id="ms-out" label={msg.modelSetup.outputPriceLabel}>
              <input id="ms-out" className="field" inputMode="decimal" value={form.outputPrice} onChange={(e) => update({ outputPrice: e.target.value })} />
            </Field>
          </div>
          <div className="tag" style={{ margin: "-6px 0 12px" }}>
            {!form.inputPrice.trim() && !form.outputPrice.trim()
              ? <>{msg.modelSetup.unpricedHint}{item.priceUrl ? <> (<Link href={item.priceUrl}>{t(msg.modelSetup.officialSite, { name: item.name })}</Link>)</> : null}</>
              : msg.modelSetup.pricedHint}
          </div>
        </>
      )}
      <Field id="ms-budget" label={msg.modelSetup.dailyBudgetLabel} hint={msg.modelSetup.dailyBudgetHint}>
        <input id="ms-budget" aria-describedby="ms-budget-hint" className="field" inputMode="decimal" value={form.dailyBudget} onChange={(e) => update({ dailyBudget: e.target.value })} />
      </Field>

      <details className="advanced" open={focusTask === "principle" ? true : undefined}>
        <summary>{msg.modelSetup.advancedSummary}</summary>
        <p className="tag">{isSubscription ? msg.modelSetup.advancedSubTasksHint : msg.modelSetup.advancedTasksHint}</p>
        <div className="task-checks">
          {tasksList.map((taskRow) => {
            const disallowed = isSubscription && !allowedSubscriptionTasks.includes(taskRow.task);
            return (
              <label key={taskRow.task} title={taskRow.hint} style={disallowed ? { opacity: 0.45 } : undefined}>
                <input type="checkbox" disabled={disallowed} checked={form.tasks.includes(taskRow.task)} onChange={() => toggle(taskRow.task)} /> {taskRow.label}
              </label>
            );
          })}
        </div>
        {form.tasks.includes("principle") && (
          <Field id="ms-principle-budget" label={msg.modelSetup.principleBudgetLabel} hint={msg.modelSetup.principleBudgetHint}>
            <input
              id="ms-principle-budget"
              aria-describedby="ms-principle-budget-hint"
              className="field"
              inputMode="decimal"
              placeholder={msg.modelSetup.principleBudgetPlaceholder}
              value={form.taskBudgets.principle ?? ""}
              onChange={(e) => update({ taskBudgets: { ...form.taskBudgets, principle: e.target.value } })}
            />
          </Field>
        )}
        {item.id !== "custom" && !isSubscription && (
          <Field id="ms-url2" label={msg.modelSetup.advancedUrlLabel}>
            <input id="ms-url2" className="field" value={form.baseUrl} placeholder={msg.modelSetup.officialDefaultUrl} onChange={(e) => update({ baseUrl: e.target.value })} />
          </Field>
        )}
        <Field id="ms-structured" label={msg.modelSetup.structuredLabel} hint={msg.modelSetup.structuredHint}>
          <select id="ms-structured" aria-describedby="ms-structured-hint" className="pick" value={form.structured} onChange={(e) => update({ structured: e.target.value as ModelForm["structured"] })}>
            <option value="native">{msg.modelSetup.structuredNative}</option>
            <option value="prompt">{msg.modelSetup.structuredPrompt}</option>
          </select>
        </Field>
        {form.protocol === "openai_chat" && (
          <Field id="ms-field" label={msg.modelSetup.maxTokensFieldLabel} hint={msg.modelSetup.maxTokensFieldHint}>
            <select id="ms-field" aria-describedby="ms-field-hint" className="pick" value={form.maxTokensField} onChange={(e) => update({ maxTokensField: e.target.value as ModelForm["maxTokensField"] })}>
              <option value="">{msg.modelSetup.maxTokensKeep}</option>
              <option value="max_tokens">max_tokens</option>
              <option value="max_completion_tokens">max_completion_tokens</option>
            </select>
          </Field>
        )}
        <Field id="ms-tokens" label={msg.modelSetup.maxOutputTokensLabel} hint={msg.modelSetup.maxOutputTokensHint}>
          <input id="ms-tokens" aria-describedby="ms-tokens-hint" className="field" inputMode="numeric" value={form.maxOutputTokens} onChange={(e) => update({ maxOutputTokens: e.target.value })} />
        </Field>
      </details>

      {focusTask && !form.tasks.includes(focusTask as ModelTask) && (
        <p className="hint-line bad">{t(msg.modelSetup.missingFocusWarn, { task: taskLabel(focusTask, ui) })}</p>
      )}
      <div className={`hint-line ${status?.bad ? "bad" : status ? "ok" : ""}`} role={status?.bad ? "alert" : "status"}>{busy === "test" && status && !status.bad ? <Wait noRole>{status.text}</Wait> : status?.text}</div>
      <div className="dialog-actions">
        <button className="ghost" onClick={onCancel} disabled={busy !== null}>{msg.common.cancel}</button>
        {failedProbe && <button className="ghost" disabled={busy !== null} onClick={() => void save(true)}>{msg.modelSetup.saveAnyway}</button>}
        <button className="primary" disabled={busy !== null} onClick={() => void save(false)}>
          {busy === "test" ? <Wait inButton>{msg.common.testing}</Wait> : busy === "save" ? <Wait inButton>{msg.common.saving}</Wait> : msg.modelSetup.testAndSave}
        </button>
      </div>
      <div className="tag">
        {msg.modelSetup.probeNotice}
        {probeCeiling(form) !== null && t(msg.modelSetup.probeCostSuffix, { cost: probeCeiling(form)!.toFixed(4) })}
      </div>
    </div>
  );
}

type Require = (task: string, resume?: () => void) => void;
const ModelSetupContext = createContext<Require>(() => undefined);
/** 遇到“还没有配置模型”时调用：弹出配置，保存后执行 resume 继续刚才的操作。 */
export const useModelSetup = () => useContext(ModelSetupContext);

export function ModelSetupProvider({ children }: { children: ReactNode }) {
  const { ui, msg, errorText } = useI18n();
  // 配置前可能有几处操作都被拒（例如连点了几段翻译）：保存后全部继续
  const [request, setRequest] = useState<{ task: string; resumes: (() => void)[] } | null>(null);
  const require = useCallback<Require>((task, resume) => setRequest((current) => ({
    task: current?.task ?? task,
    resumes: [...(current?.resumes ?? []), ...(resume ? [resume] : [])],
  })), []);
  const close = useCallback(() => setRequest(null), []);
  return (
    <ModelSetupContext.Provider value={require}>
      {children}
      {request && (
        <Modal title={msg.settings.modelPromptTitle} onClose={close} width={560}>
          <p className="d">
            {request.task ? `${taskLabel(request.task, ui)}: ` : ""}{errorText("model_configuration_required")} {msg.settings.llmDesc}
          </p>
          <ModelSetupForm focusTask={request.task} onCancel={close}
            onSaved={() => { const resumes = request.resumes; close(); resumes.forEach((resume) => resume()); }} />
        </Modal>
      )}
    </ModelSetupContext.Provider>
  );
}
