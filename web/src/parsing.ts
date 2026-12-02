// 全文 PDF 已到、段落结构还没识别出来时阅读页的提示（纯函数，可单测）。
// 段落结构决定原版视图上能不能逐段翻译、提问；识别通常几秒到一分钟。
import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export const PARSE_POLL_MS = 4000;
export const PARSE_POLL_LIMIT = 75; // 约 5 分钟后不再自动检查，用户仍可刷新

type PaperParse = { has_pdf: boolean; has_document: boolean; fulltext_status: string | null };

export function fulltextLabel(paper: PaperParse, ui: UILanguage = getUILanguage()): string | null {
  if (paper.has_pdf) return null;
  if (paper.has_document) return MESSAGES[ui].reader.parseFulltextWeb;
  return paper.fulltext_status === "available" ? null : MESSAGES[ui].reader.parseAbstractOnly;
}

export function parseNote(
  paper: PaperParse,
  timedOut = false,
  ui: UILanguage = getUILanguage(),
): { text: string; waiting: boolean } | null {
  if (!paper.has_pdf) return null;
  const r = MESSAGES[ui].reader;
  if (paper.has_document) {
    if (paper.fulltext_status !== "available") return null;
    return { text: timedOut ? r.parseAlignTimedOut : r.parseAligning, waiting: !timedOut };
  }
  if (paper.fulltext_status === "failed") {
    return { text: r.parseFailed, waiting: false };
  }
  if (paper.fulltext_status !== "available") return null;
  if (timedOut) {
    return { text: r.parseSlow, waiting: false };
  }
  return { text: r.parseRunning, waiting: true };
}

/** 轮询拿到的新状态和页面上的不同，才需要刷新阅读页。 */
export function parseChanged(shown: PaperParse, latest: PaperParse): boolean {
  return shown.has_document !== latest.has_document || shown.fulltext_status !== latest.fulltext_status;
}
