// 前端强类型中英双语消息上下文（无第三方库、无浏览器本地存储，偏好存服务端 app.local.yaml，ADR 0032）。
import { createContext, createElement, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import {
  formatMessage,
  localizeError,
  MESSAGES,
  setActiveUILanguage,
  type UILanguage,
} from "./helpers";
import type { Messages } from "./zh-CN";

export {
  formatMessage,
  getUILanguage,
  isValidBcp47,
  localizeError,
  MESSAGES,
  READING_LANGUAGE_PRESETS,
  setActiveUILanguage,
  type UILanguage,
} from "./helpers";
export type { Messages } from "./zh-CN";

export interface I18nState {
  ui: UILanguage;
  reading: string;
  msg: Messages;
  t: (template: string, vars?: Record<string, string | number>) => string;
  errorText: (codeOrMessage: string) => string;
  setLanguage: (nextUi: UILanguage, nextReading: string) => Promise<{ ui: UILanguage; reading: string }>;
}

const DEFAULT_CONTEXT: I18nState = {
  ui: "zh-CN",
  reading: "zh-CN",
  msg: MESSAGES["zh-CN"],
  t: formatMessage,
  errorText: (codeOrMessage) => localizeError(codeOrMessage, "zh-CN"),
  setLanguage: async (ui, reading) => ({ ui, reading }),
};

const I18nContext = createContext<I18nState>(DEFAULT_CONTEXT);

export function useI18n(): I18nState {
  return useContext(I18nContext);
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [ui, setUi] = useState<UILanguage>("zh-CN");
  const [reading, setReading] = useState<string>("zh-CN");

  useEffect(() => {
    let alive = true;
    api.language().then(
      (data) => {
        if (!alive) return;
        const nextUi: UILanguage = data.ui === "en" ? "en" : "zh-CN";
        setUi(nextUi);
        setReading(data.reading || nextUi);
        setActiveUILanguage(nextUi);
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, []);

  const setLanguage = useCallback(async (nextUi: UILanguage, nextReading: string) => {
    const saved = await api.saveLanguage({ ui: nextUi, reading: nextReading.trim() });
    const resolvedUi: UILanguage = saved.ui === "en" ? "en" : "zh-CN";
    setUi(resolvedUi);
    setReading(saved.reading);
    setActiveUILanguage(resolvedUi);
    return { ui: resolvedUi, reading: saved.reading };
  }, []);

  const value: I18nState = {
    ui,
    reading,
    msg: MESSAGES[ui],
    t: formatMessage,
    errorText: (codeOrMessage) => localizeError(codeOrMessage, ui),
    setLanguage,
  };

  return createElement(I18nContext.Provider, { value }, children);
}
