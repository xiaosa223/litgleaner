(() => {
  const notify = (type, fields = {}) => window.postMessage({ from: "litgleaner-extension", type, ...fields }, location.origin);
  let active = null;
  let identity = null;

  async function appIdentity() {
    identity ??= fetch("/api/instance", { redirect: "error" })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => (typeof body?.instance_id === "string" ? body.instance_id : null))
      .catch(() => null);
    const value = await identity;
    if (value === null) identity = null;
    return value;
  }

  async function syncBridge() {
    try {
      const response = await fetch("/api/browser-bridge/pair", { redirect: "error" });
      if (!response.ok) return;
      const body = await response.json();
      if (body?.url && body?.token && body?.instance_id) {
        await chrome.runtime.sendMessage({
          type: "sync-bridge",
          url: body.url,
          token: body.token,
          instance_id: body.instance_id,
        }).catch(() => null);
      }
    } catch { /* ignore when not logged in or uninitialized */ }
  }

  void syncBridge();

  function cancel(request) {
    active = null;
    request.controller.abort();
    void chrome.runtime.sendMessage({ type: "cancel", requestId: request.requestId }).catch(() => {});
  }

  function waitForCommit(request) {
    return new Promise((resolve) => {
      const signal = request.controller.signal;
      const finish = (commit) => {
        clearTimeout(timeout);
        signal.removeEventListener("abort", stop);
        request.commit = null;
        request.committed = commit;
        resolve(commit);
      };
      const stop = () => finish(false);
      const timeout = setTimeout(stop, 6000);
      signal.addEventListener("abort", stop, { once: true });
      request.commit = () => finish(true);
      notify("ready-to-attach", { requestId: request.requestId });
    });
  }

  window.addEventListener("message", async (event) => {
    if (event.source !== window || event.origin !== location.origin || event.data?.from !== "litgleaner-app") return;
    const { type, paperId, requestId } = event.data;
    if (type === "cancel") {
      if (active && active.requestId === requestId && !active.committed) cancel(active);
      return;
    }
    if (type === "commit-pdf") {
      if (active && active.requestId === requestId) active.commit?.();
      return;
    }
    if (type === "probe") {
      try {
        await syncBridge();
        const version = await chrome.runtime.sendMessage({ type: "version", identity: await appIdentity() });
        if (version) notify("available", { automatic: version.automatic === true });
      } catch { return; }
    } else if (type === "focus" && typeof requestId === "string") {
      try {
        const response = await chrome.runtime.sendMessage({ type, requestId, identity: await appIdentity() });
        if (!response?.ok) notify("browser-attention", { requestId, reason: "closed" });
      } catch {
        notify("browser-attention", { requestId, reason: "closed" });
      }
    } else if (type === "prepare" && typeof paperId === "string" && typeof requestId === "string") {
      if (active?.committed) {
        notify("prepare-failed", { requestId });
        return;
      }
      if (active) cancel(active);
      const request = { requestId, paperId, controller: new AbortController() };
      active = request;
      try {
        const response = await fetch(`/api/papers/${encodeURIComponent(paperId)}`, {
          redirect: "error", signal: request.controller.signal,
        });
        if (!response.ok) throw new Error();
        const paper = await response.json();
        if (active !== request) return;
        if (!paper.doi || paper.has_pdf) throw new Error();
        const prepared = await chrome.runtime.sendMessage({ type, paperId, requestId, doi: paper.doi, identity: await appIdentity() });
        if (active !== request) return;
        if (!prepared?.ok) throw new Error();
        notify("prepared", { requestId });
      } catch {
        if (active !== request) return;
        active = null;
        notify("prepare-failed", { requestId });
      }
    }
  });

  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (sender.id === chrome.runtime.id && !sender.tab && message.type === "identity") {
      void appIdentity().then((value) => reply({ identity: value, origin: location.origin }), () => reply({ identity: null }));
      return true;
    }
    if (sender.id !== chrome.runtime.id || !active || active.requestId !== message.requestId) return;
    if (message.type === "browser-attention") {
      notify(message.type, { requestId: message.requestId, reason: message.reason });
      reply({ ok: true });
      return;
    }
    if (message.type !== "attach-pdf" || active.paperId !== message.paperId || active.commit || active.committed) return;
    void attach(message, active).then(reply, () => reply({ ok: false }));
    return true;
  });

  async function attach({ paperId, doi, encoded, requestId }, request) {
    const { signal } = request.controller;
    const session = await fetch("/api/session", { redirect: "error", signal });
    if (!session.ok) return { ok: false };
    const { csrf_token: csrf } = await session.json();
    if (!csrf || active !== request) return { ok: false };
    const params = new URLSearchParams({ paper_id: paperId, browser_doi: doi });
    const body = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0));
    if (!(await waitForCommit(request))) {
      if (active === request) notify("attach-failed", { requestId });
      return { ok: false };
    }
    try {
      const response = await fetch(`/api/inbox/files?${params}`, {
        method: "POST",
        redirect: "error",
        signal: AbortSignal.timeout(60_000),
        headers: { "Content-Type": "application/pdf", "X-CSRF-Token": csrf },
        body,
      });
      if (!response.ok || (await response.json()).paper_id !== paperId) throw new Error();
      notify("attached", { requestId });
      return { ok: true };
    } catch {
      notify("attach-failed", { requestId });
      return { ok: false };
    } finally {
      active = null;
    }
  }
})();
