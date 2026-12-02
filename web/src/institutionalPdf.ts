import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";

export type InstitutionalStatus = "unavailable" | "idle" | "pending" | "failed" | "ready";
export type InstitutionalPdf = { status: InstitutionalStatus; detail: string | null };

export const INSTITUTIONAL_POLL_MS = 3000;

export function institutionalHint(view: InstitutionalPdf, ui: UILanguage = getUILanguage()): string {
  const m = MESSAGES[ui].institutionalPdf;
  if (view.status === "pending") return m.statusPending;
  if (view.status === "failed") return view.detail ?? m.statusFailedFallback;
  return m.statusIdle;
}

export const institutionalAction = (status: InstitutionalStatus, ui: UILanguage = getUILanguage()): string => {
  const m = MESSAGES[ui].institutionalPdf;
  return status === "failed" ? m.actionRetry : m.actionStart;
};

export const offersInstitutional = (view: InstitutionalPdf | null): view is InstitutionalPdf =>
  view !== null && view.status !== "unavailable" && view.status !== "ready";
