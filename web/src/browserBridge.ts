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

export const PAIRING_HINT = "请在当前拾穗页面打开浏览器扩展，选择「绑定当前拾穗」。同一数据目录绑定一次即可，浏览器重启或端口变化后会自动恢复。";
export const INSTALL_HINT = "在浏览器扩展管理中加载或重新加载 web/browser-extension（0.4.0），然后刷新拾穗。";

export function attentionText(reason: string | null): string {
  if (reason === "verify") return "PDF 未通过 DOI 或标题核对，请确认原文。";
  if (reason === "no-pdf") return "未找到可用的原文 PDF。";
  if (reason === "too-large") return "原文超过自动下载大小上限。";
  if (reason === "site-access") return "网站需要授权或登录，请打开原文标签页。";
  if (reason === "sign-in") return "网站未提供原文。需要学校登录时，完成登录后会自动继续。";
  if (reason === "closed") return "原文标签页已关闭。";
  if (reason === "prepare") return "扩展未能打开论文页。";
  if (reason === "timeout") return "等待超时。";
  if (reason === "unconfirmed") return "未能确认入库结果。";
  return "拾穗在后台下载并核对 PDF，请保留本页。";
}
