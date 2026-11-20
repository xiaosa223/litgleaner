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

export async function readCodexAttachment(file: File, includeImages: boolean): Promise<QaAttachment> {
  const image = images[file.type];
  const extension = file.name.split(".").pop()?.toLowerCase();
  const suffix = image ?? extension;
  if (!suffix || (image ? !includeImages : !extensions.includes(suffix))) throw new Error("当前模型或工作区不支持此附件格式");
  if (file.size === 0 || file.size > 4 * 1024 * 1024) throw new Error("附件需为 4 MB 以内的非空文件");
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
