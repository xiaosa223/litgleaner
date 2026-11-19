import { capturePdf } from "./capture.mjs";
import { loopbackOrigin, pairedOriginKey } from "./local-app.mjs";

const pendingKey = "pdf-request";
let starting = null;
let downloading = false;
let reloadTarget = null;

function localPage(sender) {
  return sender.frameId === 0 && sender.tab?.id != null && sender.documentId ? loopbackOrigin(sender.url) : null;
}

async function paired(origin) {
  return (await chrome.storage.session.get(pairedOriginKey))[pairedOriginKey] === origin;
}

async function current() {
  const stored = (await chrome.storage.session.get(pendingKey))[pendingKey];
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

async function prepare(message, sender, origin) {
  if (starting || downloading) return { ok: false };
  const { requestId, paperId, doi } = message;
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
    const pending = { requestId, paperId, doi, origin, tabId: attempt.tabId, documentId: attempt.documentId,
      targetId: target.id, expires: Date.now() + 15 * 60_000 };
    await chrome.storage.session.set({ [pendingKey]: pending });
    if (attempt.cancelled || !(await paired(origin))) throw new Error();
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

async function tryDownload(tabId, navigation = false) {
  const pending = await current();
  if (!pending || tabId !== pending.targetId || !(await paired(pending.origin))) return;
  if (downloading) {
    reloadTarget = { tabId, navigation };
    return;
  }
  downloading = true;
  try {
    const tab = await chrome.tabs.get(tabId);
    const url = tab.url?.startsWith("https://") ? new URL(tab.url) : null;
    if (!url || !(await chrome.permissions.contains({ origins: [`${url.origin}/*`] }))) {
      if (!navigation) await notify(pending, "browser-attention", { reason: "site-access" });
      return;
    }
    const [injected] = await chrome.scripting.executeScript({ target: { tabId }, injectImmediately: true,
      func: capturePdf, args: [pending.doi] });
    if (!injected?.result?.encoded) {
      await notify(pending, "browser-attention", { reason: injected?.result?.reason ?? "site-access" });
      return;
    }
    if (!(await paired(pending.origin)) || (await current())?.targetId !== pending.targetId) return;
    const result = await notify(pending, "attach-pdf", { paperId: pending.paperId, doi: pending.doi, encoded: injected.result.encoded });
    if (!result?.ok) {
      await notify(pending, "browser-attention", { reason: "verify" });
      return;
    }
    await chrome.storage.session.remove(pendingKey);
    await chrome.tabs.remove(tabId).catch(() => {});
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
});

chrome.tabs.onRemoved.addListener((tabId) => {
  void current().then(async (pending) => {
    if (pending?.targetId !== tabId && pending?.tabId !== tabId) return;
    await chrome.storage.session.remove(pendingKey);
    if (pending.tabId === tabId) await chrome.tabs.remove(pending.targetId).catch(() => {});
    else await notify(pending, "browser-attention", { reason: "closed" });
  }).catch(() => {});
});

async function handle(message, sender, origin) {
  if (message.type === "cancel") return cancel(message.requestId, sender);
  const allowed = await paired(origin);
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
