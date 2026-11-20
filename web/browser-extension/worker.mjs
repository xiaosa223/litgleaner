import { shouldReport } from "./attention.mjs";
import { capturePdf } from "./capture.mjs";
import { loopbackOrigin, pairedWith, validIdentity } from "./local-app.mjs";

const pendingKey = "pdf-request";
let starting = null;
let downloading = false;
let reloadTarget = null;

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
    if (!result) return;
    if (result.navigate && pending.stage !== "pdf") await openPdf(pending, tabId, result.navigate, tab.url);
    else if (result.encoded) await deliver(pending, tabId, result.encoded);
    else await attention(result.reason ?? "site-access");
  } catch {
    await attention("site-access");
  }
}

async function tryDownload(tabId, navigation = false) {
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
