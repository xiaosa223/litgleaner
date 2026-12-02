import { getUILanguage, MESSAGES, type UILanguage } from "../i18n/helpers.ts";
import type { QaAttachment } from "../qa";

export interface CodexModel {
  id: string;
  label: string;
  default: boolean;
  effort: string;
  efforts: string[];
  images: boolean;
}

export interface CodexItem {
  id: string;
  kind: string;
  text: string;
  status: string;
}

export interface CodexApproval {
  id: string;
  method: string;
  detail: string;
  allow: boolean;
}

export interface CodexSnapshot {
  items: CodexItem[];
  approvals: CodexApproval[];
  running: boolean;
  can_control: boolean;
  status: string;
  notice: string | null;
}

interface CodexAttachment {
  name: string;
  suffix: string;
  content: string;
}

export interface CodexTurnBody {
  session_id: string;
  text: string;
  model: string;
  effort: string | null;
  paper_id: string | null;
  page: number | null;
  selection: string | null;
  attachments: CodexAttachment[];
}

const extensions = ["pdf", "txt", "md", "csv", "json", "py", "tex", "yaml", "yml", "log"];
const images: Record<string, string> = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif" };

export const codexAccept = (includeImages: boolean) =>
  [...extensions.map((suffix) => `.${suffix}`), ...(includeImages ? Object.keys(images) : [])].join(",");

export async function readCodexAttachment(
  file: File,
  includeImages: boolean,
  ui: UILanguage = getUILanguage(),
): Promise<QaAttachment> {
  const codex = MESSAGES[ui].chat.codex;
  const image = images[file.type];
  const extension = file.name.split(".").pop()?.toLowerCase();
  const suffix = image ?? extension;
  if (!suffix || (image ? !includeImages : !extensions.includes(suffix))) throw new Error(codex.unsupportedAttachment);
  if (file.size === 0 || file.size > 4 * 1024 * 1024) throw new Error(codex.invalidAttachmentSize);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return { name: file.name.slice(0, 120), media_type: suffix, kind: image ? "image" : "text", content: btoa(binary) };
}

export function codexAttachments(files: QaAttachment[]): CodexAttachment[] {
  return files.map((file) => ({ name: file.name, suffix: file.media_type, content: file.content }));
}
