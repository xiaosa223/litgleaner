// 上传任务书等文档推断研究画像（ADR 0012）的纯逻辑：本地预检、错误提示、预填表单、自动起草标记。

import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export interface ProfileGuess { name: string; background: string; content: string; goals: string[] }
export interface NewTopicForm { name: string; background: string; content: string; goals: string }

export const MAX_DOCUMENT_BYTES = 20 * 1024 * 1024;
export const DOCUMENT_ACCEPT = ".pdf,.docx,.md,.markdown,.txt";
const SUFFIXES = [".pdf", ".docx", ".md", ".markdown", ".txt", ".text"];

export const profileForm = (guess: ProfileGuess): NewTopicForm => ({
  name: guess.name, background: guess.background, content: guess.content, goals: guess.goals.join("\n"),
});

/** 上传前在本地能看出来的问题；没有问题返回 null。 */
export function documentProblem(file: { name: string; size: number }, ui: UILanguage = getUILanguage()): string | null {
  const tp = MESSAGES[ui].topicProfile;
  const name = file.name.toLowerCase();
  if (!SUFFIXES.some((suffix) => name.endsWith(suffix))) return tp.unsupportedFormat;
  if (file.size === 0) return tp.emptyFile;
  if (file.size > MAX_DOCUMENT_BYTES) return tp.tooLarge;
  return null;
}

export function documentError(code: string, ui: UILanguage = getUILanguage()): string {
  const errors = MESSAGES[ui].topicProfile.errors as Record<string, string>;
  return errors[code] ?? errors.fallback;
}

// 用文档新建的课题：进入课题页后自动起草检索词，用户不用再点一次。只在本标签页里有效，用过即删。
const flag = (id: string) => `autodraft:${id}`;
type Storage = { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void };
const storage = (): Storage | null => (globalThis as { sessionStorage?: Storage }).sessionStorage ?? null;

export function markAutoDraft(id: string): void {
  try { storage()?.setItem(flag(id), "1"); } catch { /* 存不了就让用户手动点起草 */ }
}

export function takeAutoDraft(id: string): boolean {
  try {
    const store = storage();
    if (!store || store.getItem(flag(id)) !== "1") return false;
    store.removeItem(flag(id));
    return true;
  } catch {
    return false;
  }
}
