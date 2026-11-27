import { shouldReport } from "./attention.mjs";
import { capturePdf } from "./capture.mjs";
import { bridgeConfigKey, loopbackOrigin, pairedIdentityKey, pairedWith, validIdentity } from "./local-app.mjs";

const NATIVE_HOST = "org.litgleaner.browser_bridge";
const ALARM_NAME = "litgleaner-bridge-keepalive";
const pendingKey = "pdf-request";
const autoTaskKey = "auto-bridge-task";
const waitingTabKey = "auto-bridge-waiting-tab";
const MAX_PDF_BYTES = 20 * 1024 * 1024;

let starting = null;
let downloading = false;
let reloadTarget = null;
let polling = false;
let autoRunning = false;

function localPage(sender) {
  return sender.frameId === 0 && sender.tab?.id != null && sender.documentId ? loopbackOrigin(sender.url) : null;
}

function paired(identity) {
  return pairedWith(chrome.storage.local, identity);
}

async function current() {
  const stored = (await chrome.storage.session.get(pendingKey))[pendingKey];
  return stored?.expires > Date.now() ? stored : null;
}

async function currentAutoTask() {
  const stored = (await chrome.storage.session.get(autoTaskKey))[autoTaskKey];
  return stored?.expires > Date.now() ? stored : null;
}

async function notify(pending, type, fields = {}) {
  return chrome.tabs.sendMessage(pending.tabId, { type, requestId: pending.requestId, ...fields },
    { documentId: pending.documentId }).catch(() => null);
}

function owns(pending, sender, requestId) {
  return pending?.tabId === sender.tab.id && pending.documentId === sender.documentId
    && pending.requestId === requestId;
}

function bytesToBase64(bytes) {
  const binary = [];
  for (let start = 0; start < bytes.length; start += 0x8000) {
    binary.push(String.fromCharCode(...bytes.subarray(start, start + 0x8000)));
  }
  return btoa(binary.join(""));
}

async function fetchPdfDirect(address) {
  const url = URL.parse(address ?? "");
  if (url?.protocol !== "https:" || url.username || url.password) return null;
  try {
    const response = await fetch(url.href, {
      credentials: "include",
      redirect: "follow",
      signal: AbortSignal.timeout(30_000),
    });
    if (!response.ok || !response.body) {
      await response.body?.cancel();
      return null;
    }
    const reader = response.body.getReader();
    const chunks = [];
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > MAX_PDF_BYTES) {
        await reader.cancel();
        return { error: "too-large" };
      }
      chunks.push(value);
    }
    if (length < 5) return null;
    const bytes = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.length;
    }
    if (new TextDecoder().decode(bytes.subarray(0, 5)) !== "%PDF-") return null;
    return { bytes };
  } catch {
    return null;
  }
}

async function getBridgeConfig() {
  const stored = (await chrome.storage.local.get(bridgeConfigKey))[bridgeConfigKey];
  if (stored?.url && stored?.token && validIdentity(stored?.instance_id)) return stored;
  return null;
}

async function saveBridgeConfig(cfg) {
  if (!cfg?.url || !cfg?.token || !validIdentity(cfg?.instance_id)) return null;
  const origin = loopbackOrigin(cfg.url);
  if (!origin) return null;
  const normalized = { url: origin, token: cfg.token, instance_id: cfg.instance_id };
  await chrome.storage.local.set({
    [bridgeConfigKey]: normalized,
    [pairedIdentityKey]: cfg.instance_id,
  });
  return normalized;
}

async function discoverBridgeConfig() {
  try {
    const reply = await chrome.runtime.sendNativeMessage(NATIVE_HOST, { type: "discover" });
    if (reply?.ok) {
      const saved = await saveBridgeConfig(reply);
      if (saved) return saved;
    }
  } catch { /* native host unavailable or service stopped */ }
  return getBridgeConfig();
}

async function focusTabId(tabId) {
  if (tabId == null) return false;
  try {
    const tab = await chrome.tabs.update(tabId, { active: true });
    if (tab?.windowId != null) await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
    return true;
  } catch {
    return false;
  }
}

async function focusPendingAutoOrWaiting() {
  const activeTask = await currentAutoTask();
  if (activeTask && await focusTabId(activeTask.tabId)) return;
  const waiting = (await chrome.storage.session.get(waitingTabKey))[waitingTabKey];
  if (waiting?.tabId != null) await focusTabId(waiting.tabId);
}

async function clearWaitingTab() {
  const waiting = (await chrome.storage.session.get(waitingTabKey))[waitingTabKey];
  await chrome.storage.session.remove(waitingTabKey);
  if (waiting?.tabId != null) await chrome.tabs.remove(waiting.tabId).catch(() => {});
}

async function reportAutoResult(cfg, taskId, status, reason) {
  await fetch(`${cfg.url}/api/browser-bridge/tasks/${encodeURIComponent(taskId)}/result`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${cfg.token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ status, reason }),
    signal: AbortSignal.timeout(10_000),
  }).catch(() => null);
}

async function finishAutoTask(cfg, task, outcome) {
  const stored = await currentAutoTask();
  if (!stored || stored.taskId !== task.taskId) return;
  await chrome.storage.session.remove(autoTaskKey);
  try {
    if (outcome.bytes) {
      const response = await fetch(`${cfg.url}/api/browser-bridge/tasks/${encodeURIComponent(task.taskId)}/pdf`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${cfg.token}`,
          "Content-Type": "application/pdf",
        },
        body: outcome.bytes,
        signal: AbortSignal.timeout(60_000),
      });
      await chrome.tabs.remove(task.tabId).catch(() => {});
      if (!response.ok) {
        await reportAutoResult(cfg, task.taskId, "not_found", "verify");
      }
      return;
    }
    const status = outcome.status === "attention" ? "attention" : "not_found";
    const reason = outcome.reason ?? "no-pdf";
    await reportAutoResult(cfg, task.taskId, status, reason);
    if (status === "attention" && (reason === "sign-in" || reason === "captcha" || reason === "site-access")) {
      await chrome.storage.session.set({
        [waitingTabKey]: { tabId: task.tabId, paperId: task.paperId, doi: task.doi },
      });
    } else {
      await chrome.tabs.remove(task.tabId).catch(() => {});
    }
  } catch {
    await chrome.tabs.remove(task.tabId).catch(() => {});
  }
}

async function startAutoTask(cfg, task) {
  await clearWaitingTab();
  const prev = await currentAutoTask();
  if (prev) {
    await chrome.storage.session.remove(autoTaskKey);
    await chrome.tabs.remove(prev.tabId).catch(() => {});
  }
  const target = URL.parse(task.target_url ?? "");
  if (target?.protocol !== "https:" || target.username || target.password) {
    await reportAutoResult(cfg, task.task_id, "not_found", "no-pdf");
    return;
  }
  const tab = await chrome.tabs.create({ url: target.href, active: false });
  const record = {
    taskId: task.task_id,
    paperId: task.paper_id,
    doi: task.doi,
    stage: "article",
    tabId: tab.id,
    expires: Date.now() + 180_000,
  };
  await chrome.storage.session.set({ [autoTaskKey]: record });
}

async function stepAutoCapture(task, tabId, navigation) {
  const cfg = await getBridgeConfig();
  if (!cfg) return;
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  const url = tab?.url?.startsWith("https://") ? new URL(tab.url) : null;
  if (!url || (task.stage === "pdf" && tab.url === task.articleUrl)) return;
  if (!(await chrome.permissions.contains({ origins: [`${url.origin}/*`] }))) {
    if (shouldReport(navigation, tab.url, tab)) {
      await finishAutoTask(cfg, task, { status: "attention", reason: "site-access" });
    }
    return;
  }
  let result;
  try {
    const [injected] = await chrome.scripting.executeScript({
      target: { tabId },
      injectImmediately: true,
      func: capturePdf,
      args: [task.doi, task.stage === "pdf"],
    });
    result = injected?.result;
  } catch {
    if (shouldReport(navigation, tab.url, await chrome.tabs.get(tabId).catch(() => null))) {
      await finishAutoTask(cfg, task, { status: "attention", reason: "site-access" });
    }
    return;
  }
  if (!result || result.waiting) return;
  if (result.encoded) {
    const bytes = Uint8Array.from(atob(result.encoded), (c) => c.charCodeAt(0));
    await finishAutoTask(cfg, task, { bytes });
    return;
  }
  if (result.navigate && task.stage !== "pdf") {
    const direct = await fetchPdfDirect(result.navigate);
    if (direct?.error === "too-large") {
      await finishAutoTask(cfg, task, { status: "not_found", reason: "too-large" });
      return;
    }
    if (direct?.bytes) {
      await finishAutoTask(cfg, task, { bytes: direct.bytes });
      return;
    }
    const pdfUrl = URL.parse(result.navigate ?? "");
    if (pdfUrl?.protocol !== "https:" || pdfUrl.username || pdfUrl.password) {
      await finishAutoTask(cfg, task, { status: "not_found", reason: "no-pdf" });
      return;
    }
    await chrome.storage.session.set({
      [autoTaskKey]: { ...task, stage: "pdf", articleUrl: tab.url },
    });
    await chrome.tabs.update(tabId, { url: pdfUrl.href });
    return;
  }
  const latestTab = await chrome.tabs.get(tabId).catch(() => null);
  if (!shouldReport(navigation, tab.url, latestTab)) return;
  const reason = result.reason ?? "site-access";
  const isAttention = reason === "captcha" || reason === "sign-in" || reason === "site-access";
  await finishAutoTask(cfg, task, { status: isAttention ? "attention" : "not_found", reason });
}

async function pollLoop() {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      let cfg = await getBridgeConfig();
      if (!cfg) cfg = await discoverBridgeConfig();
      if (!cfg) break;
      let response;
      try {
        response = await fetch(`${cfg.url}/api/browser-bridge/next?wait=25&client=extension`, {
          headers: { Authorization: `Bearer ${cfg.token}` },
          signal: AbortSignal.timeout(35_000),
        });
      } catch {
        const refreshed = await discoverBridgeConfig();
        if (!refreshed || refreshed.url === cfg.url && refreshed.token === cfg.token) {
          await new Promise((r) => setTimeout(r, 3000));
        }
        continue;
      }
      if (response.status === 401 || response.status === 403) {
        const refreshed = await discoverBridgeConfig();
        if (!refreshed || refreshed.token === cfg.token) break;
        continue;
      }
      if (!response.ok) {
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }
      const data = await response.json();
      if (data?.focus) await focusPendingAutoOrWaiting();
      if (data?.task) await startAutoTask(cfg, data.task);
    }
  } finally {
    polling = false;
  }
}

function ensurePolling() {
  chrome.alarms?.create?.(ALARM_NAME, { periodInMinutes: 0.5 });
  void pollLoop().catch(() => {});
}

async function prepare(message, sender, origin) {
  if (starting || downloading) return { ok: false };
  const { requestId, paperId, doi, identity } = message;
  if (![requestId, paperId, doi].every((value) => typeof value === "string" && value.length <= 300)
    || !/^10\.\d{4,9}\/\S+$/i.test(doi)) return { ok: false };
  const attempt = { requestId, tabId: sender.tab.id, documentId: sender.documentId, cancelled: false };
  starting = attempt;
  let target;
  try {
    const previous = await current();
    if (attempt.cancelled) return { ok: false };
    if (previous && previous.tabId !== sender.tab.id) return { ok: false };
    if (previous) {
      await chrome.storage.session.remove(pendingKey);
      await chrome.tabs.remove(previous.targetId).catch(() => {});
    }
    target = await chrome.tabs.create({ url: "about:blank", windowId: sender.tab.windowId, active: false });
    const pending = { requestId, paperId, doi, origin, identity, stage: "article", tabId: attempt.tabId,
      documentId: attempt.documentId, targetId: target.id, expires: Date.now() + 15 * 60_000 };
    await chrome.storage.session.set({ [pendingKey]: pending });
    if (attempt.cancelled || !(await paired(identity))) throw new Error();
    const doiPath = doi.split("/").map(encodeURIComponent).join("/");
    await chrome.tabs.update(target.id, { url: `https://doi.org/${doiPath}` });
    return { ok: true };
  } catch {
    if (target?.id != null) {
      await chrome.storage.session.remove(pendingKey);
      await chrome.tabs.remove(target.id).catch(() => {});
    }
    return { ok: false };
  } finally {
    starting = null;
  }
}

async function openPdf(pending, tabId, address, from) {
  const url = URL.parse(address ?? "");
  if (url?.protocol !== "https:" || url.username || url.password) {
    await notify(pending, "browser-attention", { reason: "no-pdf" });
    return;
  }
  const direct = await fetchPdfDirect(url.href);
  if (direct?.error === "too-large") {
    await notify(pending, "browser-attention", { reason: "too-large" });
    return;
  }
  if (direct?.bytes) {
    await deliver(pending, tabId, bytesToBase64(direct.bytes));
    return;
  }
  await chrome.storage.session.set({ [pendingKey]: { ...pending, stage: "pdf", articleUrl: from } });
  await chrome.tabs.update(tabId, { url: url.href });
}

async function deliver(pending, tabId, encoded) {
  if (!(await paired(pending.identity)) || (await current())?.targetId !== pending.targetId) return;
  const result = await notify(pending, "attach-pdf", { paperId: pending.paperId, doi: pending.doi, encoded });
  if (!result?.ok) {
    await notify(pending, "browser-attention", { reason: "verify" });
    return;
  }
  await chrome.storage.session.remove(pendingKey);
  await chrome.tabs.remove(tabId).catch(() => {});
}

async function capture(pending, tabId, navigation) {
  const tab = await chrome.tabs.get(tabId);
  const url = tab.url?.startsWith("https://") ? new URL(tab.url) : null;
  if (!url || (pending.stage === "pdf" && tab.url === pending.articleUrl)) return;
  const attention = async (reason) => {
    if (shouldReport(navigation, tab.url, await chrome.tabs.get(tabId).catch(() => null))) {
      await notify(pending, "browser-attention", { reason });
    }
  };
  if (!(await chrome.permissions.contains({ origins: [`${url.origin}/*`] }))) {
    await attention("site-access");
    return;
  }
  try {
    const [injected] = await chrome.scripting.executeScript({ target: { tabId }, injectImmediately: true,
      func: capturePdf, args: [pending.doi, pending.stage === "pdf"] });
    const result = injected?.result;
    if (!result || result.waiting) return;
    if (result.navigate && pending.stage !== "pdf") await openPdf(pending, tabId, result.navigate, tab.url);
    else if (result.encoded) await deliver(pending, tabId, result.encoded);
    else await attention(result.reason ?? "site-access");
  } catch {
    await attention("site-access");
  }
}

async function tryDownload(tabId, navigation = false) {
  const autoTask = await currentAutoTask();
  if (autoTask && tabId === autoTask.tabId) {
    if ((autoTask.stage === "pdf" && navigation) || autoRunning) return;
    autoRunning = true;
    try {
      await stepAutoCapture(autoTask, tabId, navigation);
    } finally {
      autoRunning = false;
    }
    return;
  }
  const pending = await current();
  if (!pending || tabId !== pending.targetId || !(await paired(pending.identity))) return;
  if (pending.stage === "pdf" && navigation) return;
  if (downloading) {
    reloadTarget = { tabId, navigation };
    return;
  }
  downloading = true;
  try {
    await capture(pending, tabId, navigation);
  } catch {
    await notify(pending, "browser-attention", { reason: "site-access" });
  } finally {
    downloading = false;
    if (reloadTarget !== null) {
      const next = reloadTarget;
      reloadTarget = null;
      void tryDownload(next.tabId, next.navigation).catch(() => {});
    }
  }
}

async function focus(requestId, sender) {
  const pending = await current();
  if (!owns(pending, sender, requestId)) return { ok: false };
  await chrome.tabs.update(pending.targetId, { active: true });
  return { ok: true };
}

async function cancel(requestId, sender) {
  if (owns(starting, sender, requestId)) starting.cancelled = true;
  const pending = await current();
  if (owns(pending, sender, requestId)) {
    await chrome.storage.session.remove(pendingKey);
    await chrome.tabs.remove(pending.targetId).catch(() => {});
  }
  return { ok: true };
}

chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url || change.status === "complete") {
    void tryDownload(tabId, change.status !== "complete").catch(() => {});
  }
});

chrome.permissions.onAdded.addListener(() => {
  void current().then((pending) => pending && tryDownload(pending.targetId)).catch(() => {});
  void currentAutoTask().then((task) => task && tryDownload(task.tabId)).catch(() => {});
});

chrome.tabs.onRemoved.addListener((tabId) => {
  void currentAutoTask().then(async (task) => {
    if (task?.tabId === tabId) {
      const cfg = await getBridgeConfig();
      if (cfg) await finishAutoTask(cfg, task, { status: "attention", reason: "closed" });
    }
  }).catch(() => {});
  void (async () => {
    const waiting = (await chrome.storage.session.get(waitingTabKey))[waitingTabKey];
    if (waiting?.tabId === tabId) await chrome.storage.session.remove(waitingTabKey);
  })().catch(() => {});
  void current().then(async (pending) => {
    if (pending?.targetId !== tabId && pending?.tabId !== tabId) return;
    await chrome.storage.session.remove(pendingKey);
    if (pending.tabId === tabId) await chrome.tabs.remove(pending.targetId).catch(() => {});
    else await notify(pending, "browser-attention", { reason: "closed" });
  }).catch(() => {});
});

chrome.alarms?.onAlarm?.addListener((alarm) => {
  if (alarm.name === ALARM_NAME) ensurePolling();
});
chrome.runtime.onStartup?.addListener(() => ensurePolling());
chrome.runtime.onInstalled?.addListener(() => ensurePolling());

async function handle(message, sender, origin) {
  if (message.type === "cancel") return cancel(message.requestId, sender);
  if (message.type === "sync-bridge") {
    const saved = await saveBridgeConfig({
      url: message.url ?? origin,
      token: message.token,
      instance_id: message.instance_id,
    });
    if (saved) ensurePolling();
    return { ok: Boolean(saved) };
  }
  const allowed = validIdentity(message.identity) && await paired(message.identity);
  if (message.type === "version") return { automatic: allowed };
  if (!allowed) return { ok: false };
  if (message.type === "prepare") return prepare(message, sender, origin);
  if (message.type === "focus") return focus(message.requestId, sender);
  return { ok: false };
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  const origin = localPage(sender);
  if (sender.id !== chrome.runtime.id || !origin) return;
  void handle(message, sender, origin).then(reply, () => reply({ ok: false }));
  return true;
});

ensurePolling();
