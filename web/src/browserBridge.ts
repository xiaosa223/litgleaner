import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export type ExtensionMessage = {
  type: string;
  requestId?: string;
  automatic?: boolean;
  reason?: string;
};

export type BrowserAccess = "missing" | "unpaired" | "paired";

export function isLocalApp(): boolean {
  return location.protocol === "http:" && ["127.0.0.1", "localhost"].includes(location.hostname);
}

export function postToExtension(type: string, fields: Record<string, string> = {}): void {
  window.postMessage({ from: "litgleaner-app", type, ...fields }, location.origin);
}

export function onExtensionMessage(handler: (message: ExtensionMessage) => void): () => void {
  const receive = (event: MessageEvent) => {
    if (event.source !== window || event.origin !== location.origin || event.data?.from !== "litgleaner-extension") return;
    handler(event.data as ExtensionMessage);
  };
  window.addEventListener("message", receive);
  return () => window.removeEventListener("message", receive);
}

export function watchBrowserAccess(update: (access: BrowserAccess) => void): () => void {
  const stop = onExtensionMessage(({ type, automatic }) => {
    if (type === "available") update(automatic === true ? "paired" : "unpaired");
  });
  const probe = () => {
    if (isLocalApp()) postToExtension("probe");
  };
  probe();
  window.addEventListener("focus", probe);
  return () => {
    stop();
    window.removeEventListener("focus", probe);
  };
}

export const pairingHint = (ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].browserBridge.pairingHint;

export const installHint = (ui: UILanguage = getUILanguage()): string =>
  MESSAGES[ui].browserBridge.installHint;

export function attentionText(reason: string | null, ui: UILanguage = getUILanguage()): string {
  const m = MESSAGES[ui].browserBridge;
  if (reason === "verify") return m.reasonVerify;
  if (reason === "no-pdf") return m.reasonNoPdf;
  if (reason === "too-large") return m.reasonTooLarge;
  if (reason === "site-access") return m.reasonSiteAccess;
  if (reason === "sign-in") return m.reasonSignIn;
  if (reason === "closed") return m.reasonClosed;
  if (reason === "prepare") return m.reasonPrepare;
  if (reason === "timeout") return m.reasonTimeout;
  if (reason === "unconfirmed") return m.reasonUnconfirmed;
  return m.reasonDefault;
}
