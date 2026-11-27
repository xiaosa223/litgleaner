// 纯逻辑国际化辅助函数（不依赖 React 与 DOM，供 node --test 与各模块安全复用）。
import { en } from "./en.ts";
import { zhCN, type Messages } from "./zh-CN.ts";

export type UILanguage = "zh-CN" | "en";

export const MESSAGES: Record<UILanguage, Messages> = {
  "zh-CN": zhCN,
  en,
};

export const READING_LANGUAGE_PRESETS: readonly { code: string; label: string }[] = [
  { code: "zh-CN", label: "简体中文 (zh-CN)" },
  { code: "en", label: "English (en)" },
  { code: "ja", label: "日本語 (ja)" },
  { code: "ko", label: "한국어 (ko)" },
  { code: "fr", label: "Français (fr)" },
  { code: "de", label: "Deutsch (de)" },
  { code: "es", label: "Español (es)" },
  { code: "pt-BR", label: "Português (pt-BR)" },
  { code: "ru", label: "Русский (ru)" },
  { code: "ar", label: "العربية (ar)" },
];

const BCP47_RE = /^[A-Za-z]{2,3}(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|\d{3}))?(?:-(?:[A-Za-z0-9]{5,8}|\d[A-Za-z0-9]{3}))*$/;

export function isValidBcp47(tag: string): boolean {
  const trimmed = tag.trim();
  return Boolean(trimmed) && BCP47_RE.test(trimmed);
}

export function formatMessage(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) =>
    Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : match,
  );
}

let activeLanguage: UILanguage = "zh-CN";

export function getUILanguage(): UILanguage {
  return activeLanguage;
}

export function setActiveUILanguage(ui: UILanguage): void {
  activeLanguage = ui;
  if (typeof document !== "undefined") {
    document.documentElement.lang = ui;
    document.title = MESSAGES[ui].common.pageTitle;
  }
}

export function localizeError(codeOrMessage: string, ui: UILanguage = activeLanguage): string {
  const errors = MESSAGES[ui].errors as Record<string, string>;
  return errors[codeOrMessage] ?? codeOrMessage;
}
