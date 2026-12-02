// 后端已核验的问答；作者、用户和模型来源分别保留。
import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export interface QaSelection { text: string; page: number | null }
export interface QaAttachment {
  name: string;
  media_type: string;
  kind: "text" | "image";
  content: string;
}
export interface QaAttachmentMeta {
  name: string;
  media_type: string;
  kind: "text" | "image";
  content?: string;
}
export interface QaSubmission {
  text: string;
  selection: string | null;
  page: number | null;
  request_id: string;
  attachments?: QaAttachment[];
}
export interface QaCitation { paper_id: string; page: number; quote: string }
export interface QaNoteCitation {
  paper_id: string; source_id: string; quote: string; kind: "note" | "question";
}
export interface QaStatement {
  text: string; inference: boolean; citations: QaCitation[];
  note_citations: QaNoteCitation[]; mentioned_paper_ids: string[];
}
export type QaScope = { scope: "paper"; paperId: string } | { scope: "library" } | { scope: "canvas"; canvasId: string };
export interface QaThread {
  id: string; scope: "paper" | "library" | "canvas"; paper_id: string | null; canvas_id?: string | null; title: string;
  created_at: string; updated_at: string; last_question: string | null;
}
export interface QaView {
  question: {
    id: string; paper_id: string | null; text: string; selection: string | null;
    page: number | null; request_id: string; created_at: string;
    attachments?: QaAttachmentMeta[];
  };
  thread_id: string;
  answer: { id: string; statements: QaStatement[]; model: string; context?: { papers?: Record<string, string> } } | null;
  state: "queued" | "retrying" | "done" | "failed" | "configuration_required" | "budget_exceeded";
  code: string | null;
}

export const qaWaiting = (view: QaView): boolean => !view.answer && view.state !== "failed" && view.state !== "done";

export function selectForQa(text: string | null, page: number | null, ui: UILanguage = getUILanguage()): QaSelection | null {
  if (text && text.length > 6000) throw new Error(MESSAGES[ui].chat.qa.selectionTooLong);
  return text ? { text, page } : null;
}

export function qaStatementText(
  text: string,
  papers: Record<string, string> = {},
  ui: UILanguage = getUILanguage(),
): string {
  const wrap = MESSAGES[ui].chat.qa.paperRefWrap;
  return text.replace(/\[\[paper:([^\]]+)\]\]/g, (_marker, id: string) =>
    formatMessage(wrap, { title: papers[id] || id }),
  );
}

export function mergeQa(current: QaView[], incoming: QaView[]): QaView[] {
  const rows = new Map(current.map((row) => [row.question.id, row]));
  for (const row of incoming) {
    const previous = rows.get(row.question.id);
    // 在途的旧历史响应不能把已经收到的答案退回排队状态。
    if (!previous?.answer || row.answer) rows.set(row.question.id, row);
  }
  return [...rows.values()].sort((a, b) =>
    a.question.created_at.localeCompare(b.question.created_at) || a.question.id.localeCompare(b.question.id));
}

function sameAttachments(a?: QaAttachment[], b?: QaAttachment[]): boolean {
  const left = a ?? [];
  const right = b ?? [];
  return (
    left.length === right.length &&
    left.every(
      (item, index) =>
        item.name === right[index].name &&
        item.media_type === right[index].media_type &&
        item.kind === right[index].kind &&
        item.content === right[index].content,
    )
  );
}

export function submission(
  text: string,
  selected: QaSelection | null,
  previous: QaSubmission | null,
  attachments: QaAttachment[] = [],
): QaSubmission {
  const fields: Omit<QaSubmission, "request_id"> = {
    text: text.trim(),
    selection: selected?.text ?? null,
    page: selected?.page ?? null,
    ...(attachments.length > 0 ? { attachments } : {}),
  };
  if (
    previous &&
    previous.text === fields.text &&
    previous.selection === fields.selection &&
    previous.page === fields.page &&
    sameAttachments(previous.attachments, fields.attachments)
  ) {
    return previous;
  }
  return { ...fields, request_id: crypto.randomUUID() };
}

const IMAGE_MIME = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
const MAX_TEXT_CHARS = 6000;

export async function readQaAttachment(file: File, ui: UILanguage = getUILanguage()): Promise<QaAttachment> {
  const msg = MESSAGES[ui].chat.qa;
  const name = file.name.trim() || "attachment";
  const type = (file.type || "").toLowerCase();
  if (IMAGE_MIME.has(type)) {
    if (file.size > MAX_IMAGE_BYTES) throw new Error(msg.imageTooLarge);
    const buffer = await file.arrayBuffer();
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return { name, media_type: type, kind: "image", content: btoa(binary) };
  }
  const text = (await file.text()).trim();
  if (!text) throw new Error(formatMessage(msg.attachmentEmpty, { name }));
  if (text.length > MAX_TEXT_CHARS) {
    throw new Error(formatMessage(msg.textAttachmentTooLong, { name, limit: MAX_TEXT_CHARS }));
  }
  return {
    name,
    media_type: type || "text/plain",
    kind: "text",
    content: text,
  };
}

export function qaStatus(view: QaView, ui: UILanguage = getUILanguage()): string {
  const msg = MESSAGES[ui].chat.qa;
  switch (view.state) {
    case "queued": return msg.statusQueued;
    case "retrying": return msg.statusRetrying;
    case "configuration_required": return msg.statusConfigRequired;
    case "budget_exceeded": return msg.statusBudgetExceeded;
    case "failed": return msg.statusFailed;
    case "done": return msg.statusDoneEmpty;
  }
}
