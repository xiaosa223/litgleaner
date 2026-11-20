export type InstitutionalStatus = "unavailable" | "idle" | "pending" | "failed" | "ready";
export type InstitutionalPdf = { status: InstitutionalStatus; detail: string | null };

export const INSTITUTIONAL_POLL_MS = 3000;

export function institutionalHint(view: InstitutionalPdf): string {
  if (view.status === "pending") return "InstSci 正在下载。需要学校登录时，请在它弹出的浏览器窗口里完成，完成后自动继续。";
  if (view.status === "failed") return view.detail ?? "下载未完成，可以重试。";
  return "由本机 InstSci 打开独立浏览器，用学校订阅只下载这一篇。";
}

export const institutionalAction = (status: InstitutionalStatus): string =>
  status === "failed" ? "重试学校订阅下载" : "用学校订阅下载（InstSci）";

export const offersInstitutional = (view: InstitutionalPdf | null): view is InstitutionalPdf =>
  view !== null && view.status !== "unavailable" && view.status !== "ready";
