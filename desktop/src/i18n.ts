import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

export type DesktopLocale = "zh-CN" | "en";

export interface DesktopMessages {
  readonly productName: string;
  readonly loadingAsset: string;
  readonly trayOpenReader: string;
  readonly trayQuit: string;
  readonly menuFile: string;
  readonly menuEdit: string;
  readonly menuView: string;
  readonly menuWindow: string;
  readonly menuHide: string;
  readonly menuHideOthers: string;
  readonly menuShowAll: string;
  readonly menuQuit: string;
  readonly menuCloseWindow: string;
  readonly startFailureMessage: string;
  readonly startFailureDetail: string;
  readonly logNone: string;
  readonly quitButton: string;
  readonly unexpectedExitMessage: string;
  readonly unexpectedExitDetail: string;
  readonly restartButton: string;
  readonly logStarting: string;
  readonly startTimeout: string;
  readonly launchUrlReady: string;
  readonly pythonSpawnFailed: string;
  readonly logExited: string;
  readonly startFailedExit: string;
}

export const DESKTOP_MESSAGES: Readonly<Record<DesktopLocale, DesktopMessages>> = {
  "zh-CN": {
    productName: "拾穗 LitGleaner",
    loadingAsset: "loading.html",
    trayOpenReader: "打开领读器",
    trayQuit: "退出拾穗",
    menuFile: "文件",
    menuEdit: "编辑",
    menuView: "视图",
    menuWindow: "窗口",
    menuHide: "隐藏拾穗",
    menuHideOthers: "隐藏其他",
    menuShowAll: "全部显示",
    menuQuit: "退出拾穗",
    menuCloseWindow: "关闭窗口",
    startFailureMessage: "拾穗没能启动：{reason}",
    startFailureDetail: "{tail}\n\n完整日志：{logFile}",
    logNone: "无",
    quitButton: "退出",
    unexpectedExitMessage: "拾穗的后台服务意外退出（代码 {code}）",
    unexpectedExitDetail: "日志：{logFile}",
    restartButton: "重新启动",
    logStarting: "--- {timestamp} 启动服务 ---",
    startTimeout: "服务在规定时间内没有就绪",
    launchUrlReady: "领读器启动链接已就绪",
    pythonSpawnFailed: "无法启动内置 Python：{reason}",
    logExited: "--- 服务退出，代码 {code} ---",
    startFailedExit: "服务启动失败（退出代码 {code}）",
  },
  en: {
    productName: "LitGleaner",
    loadingAsset: "loading-en.html",
    trayOpenReader: "Open LitGleaner",
    trayQuit: "Quit LitGleaner",
    menuFile: "File",
    menuEdit: "Edit",
    menuView: "View",
    menuWindow: "Window",
    menuHide: "Hide LitGleaner",
    menuHideOthers: "Hide Others",
    menuShowAll: "Show All",
    menuQuit: "Quit LitGleaner",
    menuCloseWindow: "Close Window",
    startFailureMessage: "LitGleaner could not start: {reason}",
    startFailureDetail: "{tail}\n\nFull log: {logFile}",
    logNone: "none",
    quitButton: "Quit",
    unexpectedExitMessage: "LitGleaner background service exited unexpectedly (code {code})",
    unexpectedExitDetail: "Log: {logFile}",
    restartButton: "Restart",
    logStarting: "--- {timestamp} starting service ---",
    startTimeout: "Local service did not become ready in time",
    launchUrlReady: "Reader launch URL ready",
    pythonSpawnFailed: "Failed to launch bundled Python: {reason}",
    logExited: "--- service exited with code {code} ---",
    startFailedExit: "Service startup failed (exit code {code})",
  },
};

export function normalizeDesktopLocale(raw: string | null | undefined): DesktopLocale {
  const normalized = (raw ?? "").trim().toLowerCase();
  if (normalized.startsWith("zh")) return "zh-CN";
  return "en";
}

function stripYamlComment(line: string): string {
  let quote: "'" | '"' | null = null;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (quote) {
      if (ch === "\\" && quote === '"' && i + 1 < line.length) {
        i += 1;
        continue;
      }
      if (ch === quote) quote = null;
      continue;
    }
    if (ch === "'" || ch === '"') {
      quote = ch;
    } else if (ch === "#") {
      return line.slice(0, i);
    }
  }
  return line;
}

function unquoteYamlScalar(raw: string): string {
  const trimmed = raw.trim();
  if ((trimmed.startsWith('"') && trimmed.endsWith('"')) || (trimmed.startsWith("'") && trimmed.endsWith("'"))) {
    return trimmed.slice(1, -1).trim();
  }
  return trimmed;
}

export function parseUiLanguageFromYaml(content: string): DesktopLocale | null {
  const lines = content.split(/\r?\n/);
  let inLanguageBlock = false;
  let blockIndent = -1;

  for (const rawLine of lines) {
    const clean = stripYamlComment(rawLine);
    if (!clean.trim()) continue;
    const indent = clean.length - clean.trimStart().length;
    const trimmed = clean.trim();

    if (inLanguageBlock) {
      if (indent <= blockIndent) {
        inLanguageBlock = false;
      } else {
        const uiMatch = /^ui\s*:\s*(.+)$/.exec(trimmed);
        if (uiMatch) {
          const tag = unquoteYamlScalar(uiMatch[1]);
          if (tag === "zh-CN" || tag === "en") return tag;
        }
        continue;
      }
    }

    if (indent === 0) {
      const flowMatch = /^language\s*:\s*\{([^}]*)\}\s*$/.exec(trimmed);
      if (flowMatch) {
        const uiFlowMatch = /(?:^|,)\s*ui\s*:\s*([^,}]+)/.exec(flowMatch[1]);
        if (uiFlowMatch) {
          const tag = unquoteYamlScalar(uiFlowMatch[1]);
          if (tag === "zh-CN" || tag === "en") return tag;
        }
        continue;
      }
      if (/^language\s*:\s*$/.test(trimmed)) {
        inLanguageBlock = true;
        blockIndent = indent;
      }
    }
  }

  return null;
}

export function readConfiguredLocale(configDir: string): DesktopLocale | null {
  const overlayPath = join(configDir, "app.local.yaml");
  if (!existsSync(overlayPath)) return null;
  try {
    return parseUiLanguageFromYaml(readFileSync(overlayPath, "utf-8"));
  } catch {
    return null;
  }
}

export function resolveDesktopLocale(
  configDir: string,
  systemLocale: string | null | undefined,
): DesktopLocale {
  return readConfiguredLocale(configDir) ?? normalizeDesktopLocale(systemLocale);
}

export function formatDesktopMessage(
  template: string,
  vars?: Record<string, string | number>,
): string {
  if (!vars) return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) =>
    Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : match,
  );
}

export function desktopMessages(locale: DesktopLocale): DesktopMessages {
  return DESKTOP_MESSAGES[locale];
}
