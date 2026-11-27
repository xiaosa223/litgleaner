// 加载失败时给用户看的话：网络层的失败（服务没在运行）浏览器只给英文的 “Failed to fetch”，换成可行动提示并翻译已知错误码。
import { getUILanguage, localizeError, MESSAGES } from "./i18n/helpers.ts";

export const OFFLINE = MESSAGES["zh-CN"].common.offline;

export function loadErrorMessage(error: unknown): string {
  const ui = getUILanguage();
  if (error instanceof TypeError) return MESSAGES[ui].common.offline;
  if (error instanceof Error && error.message) return localizeError(error.message, ui);
  return MESSAGES[ui].common.unknownError;
}
