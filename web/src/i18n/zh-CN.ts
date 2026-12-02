// 简体中文界面文案表（与 en.ts 保持键名与占位符完全一致，ADR 0032）。
import { coreZhCN } from "./zh-CN/core.ts";
import { knowledgeZhCN } from "./zh-CN/knowledge.ts";
import { readerZhCN } from "./zh-CN/reader.ts";
import { settingsZhCN } from "./zh-CN/settings.ts";
import { topicsZhCN } from "./zh-CN/topics.ts";

export const zhCN = {
  ...coreZhCN,
  ...settingsZhCN,
  ...readerZhCN,
  ...topicsZhCN,
  ...knowledgeZhCN,
} as const;

type DeepWiden<T> = T extends string
  ? string
  : { [K in keyof T]: DeepWiden<T[K]> };

export type Messages = DeepWiden<typeof zhCN>;
