import { coreEn } from "./en/core.ts";
import { knowledgeEn } from "./en/knowledge.ts";
import { readerEn } from "./en/reader.ts";
import { settingsEn } from "./en/settings.ts";
import { topicsEn } from "./en/topics.ts";
import type { Messages } from "./zh-CN.ts";

export const en: Messages = {
  ...coreEn,
  ...settingsEn,
  ...readerEn,
  ...topicsEn,
  ...knowledgeEn,
};
